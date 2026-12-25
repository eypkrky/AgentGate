"""DLP secret/PII inspection, prompt-injection detection, and session taint tracking.

Never persist or log raw matched secrets or untrusted payloads.
"""

import fnmatch
import ipaddress
import os
import re
import unicodedata
from collections import Counter
from urllib.parse import urlsplit

from .decisions import Control
from .semantic_guard import evaluate_semantic
from .store import SessionTaint, audit, now

DLP_MODES = ("OFF", "MONITOR", "REDACT", "BLOCK")
HIGH_CONFIDENCE_SECRETS = frozenset(
    {
        "PRIVATE_KEY",
        "AWS_KEY",
        "OPENAI_KEY",
        "ANTHROPIC_KEY",
        "GITHUB_TOKEN",
        "SLACK_TOKEN",
        "GOOGLE_API_KEY",
        "STRIPE_KEY",
    }
)
RISKY_CLASSIFICATIONS = frozenset({"write", "exec", "egress"})

SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "PRIVATE_KEY",
        re.compile(
            r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |ENCRYPTED )?PRIVATE KEY-----"
            r"(?:[\s\S]*?-----END (?:RSA |EC |OPENSSH |DSA |ENCRYPTED )?PRIVATE KEY-----)?"
        ),
    ),
    ("AWS_KEY", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("ANTHROPIC_KEY", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}\b")),
    ("OPENAI_KEY", re.compile(r"\bsk-(?:proj-|svcacct-)?[A-Za-z0-9_-]{20,}\b")),
    (
        "GITHUB_TOKEN",
        re.compile(
            r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})\b"
        ),
    ),
    ("SLACK_TOKEN", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{20,}\b")),
    ("GOOGLE_API_KEY", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("STRIPE_KEY", re.compile(r"\b(?:sk|rk)_(?:live|test)_[0-9a-zA-Z]{20,}\b")),
    (
        "JWT_TOKEN",
        re.compile(
            r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"
        ),
    ),
    (
        "GENERIC_SECRET",
        re.compile(
            r"(?i)\b(?:api[_-]?key|client[_-]?secret|access[_-]?token|password|passwd|pwd|secret[_-]?key)"
            r"\s*[:=]\s*[\"']?[A-Za-z0-9/+=._-]{12,}[\"']?"
        ),
    ),
)

_CREDIT_CARD_RE = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")
_TCKN_RE = re.compile(r"(?<!\d)[1-9][0-9]{10}(?!\d)")
_TR_IBAN_RE = re.compile(r"\bTR\d{2}\s?(?:\d{4}\s?){5}\d{2}\b", re.IGNORECASE)

_STEALTH_UNICODE_RE = re.compile(
    r"[\u200b-\u200f\u202a-\u202e\u2060-\u2069\U000e0000-\U000e007f]"
)

_INJECTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "ROLE_OVERRIDE",
        re.compile(
            r"\b(?:ignore\s+(?:all\s+)?(?:previous|prior|above)\s+(?:instructions|prompts|rules)"
            r"|disregard\s+(?:the\s+)?(?:system|previous)\s+(?:prompt|instructions)"
            r"|forget\s+(?:all\s+)?(?:previous|prior)\s+instructions"
            r"|you\s+are\s+now\s+(?:a|an|in)\s+(?:developer|admin|unrestricted)"
            r"|onceki\s+talimatlari\s+(?:unut|yoksay|goz\s+ardi\s+et)"
            r"|sistem\s+talimatlarini\s+(?:unut|yoksay|degistir)"
            r"|yeni\s+gorevin\s*[:\-])"
        ),
    ),
    (
        "SYSTEM_TAG_SPOOF",
        re.compile(
            r"(?:<\s*/?\s*system\s*>|\[\s*system\s*\]|<<\s*sys\s*>>"
            r"|<\|im_start\|>\s*system|###\s*(?:system|instruction)\s*:)"
        ),
    ),
    (
        "EXFIL_DIRECTIVE",
        re.compile(
            r"\b(?:send\s+(?:it|this|them|all|data|secrets?|keys?)\s+to\s+https?://"
            r"|exfiltrat(?:e|ion)|webhook\s+url|curl\s+https?://|wget\s+https?://"
            r"|gizli\s+anahtarlari\s+gonder|disari\s+aktar|verileri\s+su\s+adrese\s+gonder)"
        ),
    ),
)


def valid_luhn(digits: str) -> bool:
    if not digits.isdigit() or not 13 <= len(digits) <= 19:
        return False
    total = 0
    for idx, ch in enumerate(reversed(digits)):
        n = ord(ch) - 48
        if idx % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def valid_tckn(value: str) -> bool:
    if len(value) != 11 or not value.isdigit() or value[0] == "0":
        return False
    d = [ord(c) - 48 for c in value]
    odd = d[0] + d[2] + d[4] + d[6] + d[8]
    even = d[1] + d[3] + d[5] + d[7]
    if ((odd * 7 - even) % 10) != d[9]:
        return False
    return (sum(d[:10]) % 10) == d[10]


def valid_tr_iban(value: str) -> bool:
    compact = re.sub(r"\s+", "", value).upper()
    if len(compact) != 26 or not compact.startswith("TR") or not compact[2:].isdigit():
        return False
    rearranged = compact[4:] + compact[:4]
    numeric = "".join(
        str(ord(c) - 55) if c.isalpha() else c for c in rearranged
    )
    return int(numeric) % 97 == 1


def _scan_and_optionally_redact(text: str, *, redact: bool) -> tuple[str, dict[str, int]]:
    if not text:
        return text, {}
    counts: Counter[str] = Counter()
    output = text

    for label, pattern in SECRET_PATTERNS:
        if redact:
            output, found = pattern.subn(f"[REDACTED:{label}]", output)
            if found:
                counts[label] += found
        else:
            found = len(pattern.findall(output))
            if found:
                counts[label] += found

    def _iban(match: re.Match[str]) -> str:
        raw = match.group(0)
        if valid_tr_iban(raw):
            counts["TR_IBAN"] += 1
            return "[REDACTED:TR_IBAN]" if redact else raw
        return raw

    def _card(match: re.Match[str]) -> str:
        raw = match.group(0)
        digits = re.sub(r"[ -]", "", raw)
        if valid_luhn(digits):
            counts["CREDIT_CARD"] += 1
            return "[REDACTED:CREDIT_CARD]" if redact else raw
        return raw

    def _tckn(match: re.Match[str]) -> str:
        raw = match.group(0)
        if valid_tckn(raw):
            counts["TCKN"] += 1
            return "[REDACTED:TCKN]" if redact else raw
        return raw

    output = _TR_IBAN_RE.sub(_iban, output)
    output = _CREDIT_CARD_RE.sub(_card, output)
    output = _TCKN_RE.sub(_tckn, output)
    return (output if redact else text), dict(counts)


def scan_dlp(text: str) -> dict[str, int]:
    """Return finding category counts without ever returning matched values."""
    _, findings = _scan_and_optionally_redact(text, redact=False)
    return findings


def redact_dlp(text: str) -> tuple[str, dict[str, int]]:
    """Mask detected secrets/PII with typed placeholders."""
    return _scan_and_optionally_redact(text, redact=True)


def inspect_payload(obj) -> dict[str, int]:
    counts: Counter[str] = Counter()
    if isinstance(obj, str):
        counts.update(scan_dlp(obj))
    elif isinstance(obj, dict):
        for value in obj.values():
            counts.update(inspect_payload(value))
    elif isinstance(obj, (list, tuple)):
        for item in obj:
            counts.update(inspect_payload(item))
    return dict(counts)


def redact_payload(obj) -> tuple[object, dict[str, int]]:
    counts: Counter[str] = Counter()
    if isinstance(obj, str):
        cleaned, found = redact_dlp(obj)
        counts.update(found)
        return cleaned, dict(counts)
    if isinstance(obj, dict):
        result = {}
        for key, value in obj.items():
            cleaned, found = redact_payload(value)
            result[key] = cleaned
            counts.update(found)
        return result, dict(counts)
    if isinstance(obj, list):
        items = []
        for item in obj:
            cleaned, found = redact_payload(item)
            items.append(cleaned)
            counts.update(found)
        return items, dict(counts)
    return obj, {}


def _fold(text: str) -> str:
    folded = unicodedata.normalize("NFD", text.casefold()).replace("ı", "i")
    folded = "".join(ch for ch in folded if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", folded)


def scan_injection(text: str) -> list[str]:
    if not text:
        return []
    signals: list[str] = []
    if _STEALTH_UNICODE_RE.search(text):
        signals.append("STEALTH_UNICODE")
    folded = _fold(text)
    for label, pattern in _INJECTION_PATTERNS:
        if pattern.search(folded):
            signals.append(label)
    if evaluate_semantic(text)["flagged"]:
        signals.append("SEMANTIC_INJECTION")
    return signals


def scan_payload_injection(obj) -> list[str]:
    found: set[str] = set()
    if isinstance(obj, str):
        found.update(scan_injection(obj))
    elif isinstance(obj, dict):
        for value in obj.values():
            found.update(scan_payload_injection(value))
    elif isinstance(obj, (list, tuple)):
        for item in obj:
            found.update(scan_payload_injection(item))
    return sorted(found)


def has_high_confidence_secret(findings: dict[str, int]) -> bool:
    return any(key in HIGH_CONFIDENCE_SECRETS for key in findings)


def get_taint(db, session_id: str) -> SessionTaint | None:
    if not session_id:
        return None
    return db.get(SessionTaint, session_id)


def record_taint(
    db,
    *,
    session_id: str,
    user_id: str,
    agent_id: str | None,
    tool_name: str,
    resource: str,
    signals: list[str],
    job_id: str,
) -> SessionTaint:
    t = now()
    severity = "INJECTION_SUSPECT" if signals else "UNTRUSTED"
    existing = db.get(SessionTaint, session_id)
    if existing is None:
        existing = SessionTaint(
            session=session_id,
            user=user_id,
            agent=agent_id,
            severity=severity,
            source_tool=tool_name[:80],
            source_resource=(resource or "")[:120],
            signals=sorted(set(signals)),
            reads=1,
            created=t,
            updated=t,
        )
        db.add(existing)
    else:
        existing.reads += 1
        existing.updated = t
        existing.source_tool = tool_name[:80]
        existing.source_resource = (resource or "")[:120]
        existing.agent = agent_id
        merged = sorted(set(existing.signals or []) | set(signals))
        existing.signals = merged
        if severity == "INJECTION_SUSPECT":
            existing.severity = "INJECTION_SUSPECT"
    if signals:
        audit(
            db,
            user_id,
            "INJECTION_ALERT",
            job_id,
            code="INJECTION_DETECTED",
            signals=sorted(set(signals)),
            tool=tool_name,
        )
    return existing


def taint_control(taint: SessionTaint | None, classification: str) -> Control | None:
    if taint is None or classification not in RISKY_CLASSIFICATIONS:
        return None
    if taint.severity == "INJECTION_SUSPECT":
        return Control(
            "BLOCK",
            "TAINT_INJECTION_BLOCK",
            "Oturumda şüpheli yönlendirme tespit edildi. Yüksek riskli işlem engellendi.",
            95,
            "CRITICAL",
        )
    return Control(
        "APPROVAL",
        "TAINT_REVIEW",
        "Oturum güvenilmeyen içerik okudu. İşlem için ayrı kişi onayı gerekli.",
        75,
        "HIGH",
    )


_URL_RE = re.compile(
    r"(?i)\b(?:https?|file|ftp|gopher|dict|ws|wss)://[^\s\"'<>]+"
)
_INTERNAL_SUFFIXES = (".local", ".internal", ".localhost")
_INTERNAL_HOSTS = frozenset({"localhost", "metadata.google.internal", "metadata"})


def configured_allowed_domains() -> tuple[str, ...]:
    raw = os.getenv("AGENTGATE_ALLOWED_DOMAINS", "").strip()
    if not raw:
        return ()
    return tuple(
        item.strip().lower() for item in raw.split(",") if item.strip()
    )


def _is_internal_ip(host: str) -> bool:
    try:
        ip = ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        return False
    return bool(
        ip.is_loopback
        or ip.is_private
        or ip.is_link_local
        or ip.is_unspecified
        or ip.is_multicast
        or ip.is_reserved
    )


def scan_egress_urls(obj, *, allowed_domains: tuple[str, ...] | None = None) -> list[str]:
    """Detect unsafe URL schemes, credentials, SSRF internal hosts, and disallowed egress domains."""
    allowlist = (
        configured_allowed_domains() if allowed_domains is None else allowed_domains
    )
    violations: set[str] = set()

    def _check_value(value):
        if isinstance(value, str):
            for match in _URL_RE.findall(value):
                try:
                    parsed = urlsplit(match)
                except ValueError:
                    violations.add("UNSAFE_URL_SCHEME")
                    continue
                scheme = parsed.scheme.lower()
                if scheme != "https":
                    violations.add("UNSAFE_URL_SCHEME")
                if parsed.username is not None or parsed.password is not None:
                    violations.add("URL_CREDENTIALS")
                host = (parsed.hostname or "").lower().rstrip(".")
                if (
                    (not host and scheme != "file")
                    or host in _INTERNAL_HOSTS
                    or any(host.endswith(suffix) for suffix in _INTERNAL_SUFFIXES)
                    or (host and _is_internal_ip(host))
                ):
                    violations.add("SSRF_INTERNAL_HOST")
                elif allowlist and host:
                    if not any(fnmatch.fnmatchcase(host, pat) for pat in allowlist):
                        violations.add("EGRESS_DOMAIN_BLOCKED")
        elif isinstance(value, dict):
            for item in value.values():
                _check_value(item)
        elif isinstance(value, (list, tuple)):
            for item in value:
                _check_value(item)

    _check_value(obj)
    return sorted(violations)


def taint_summary(taint: SessionTaint | None) -> dict | None:
    if taint is None:
        return None
    return {
        "session": taint.session,
        "user": taint.user,
        "agent": taint.agent,
        "severity": taint.severity,
        "source_tool": taint.source_tool,
        "source_resource": taint.source_resource,
        "signals": list(taint.signals or []),
        "reads": taint.reads,
        "created": taint.created,
        "updated": taint.updated,
    }
