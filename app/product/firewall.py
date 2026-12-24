"""Declarative firewall policy engine, built-in sensitive path guardrails, and admin API."""

import fnmatch
import json
import os
import re
from dataclasses import dataclass
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import Field

from .auth import Body, admin, session
from .decisions import ORDER, Control, decide, escalate
from .inspector import (
    DLP_MODES,
    has_high_confidence_secret,
    inspect_payload,
    scan_egress_urls,
    scan_payload_injection,
    taint_control,
    taint_summary,
)
from .store import FirewallRule, Job, SessionTaint, audit, lock, now, uid
from .tools import Action

router = APIRouter(prefix="/v1/firewall")

MAX_RULES = 1000
IMPORT_BYTES = 2_000_000
EVALUATE_BYTES = 800_000

SENSITIVE_PATTERNS: tuple[str, ...] = (
    "*.env",
    "*.env.*",
    ".env",
    ".env.*",
    "*.pem",
    "*.key",
    "*.pfx",
    "*.p12",
    "*id_rsa*",
    "*id_ed25519*",
    "*credentials*",
    "*secret*",
    ".git/*",
    "*.sqlite*",
    "*.db",
)

DLP_STRICTNESS = {mode: idx for idx, mode in enumerate(DLP_MODES)}


def _valid_pattern(value: str) -> bool:
    if not value or len(value) > 120:
        return False
    if value.count("*") + value.count("?") > 8:
        return False
    return bool(re.fullmatch(r"[A-Za-z0-9_.*?:/\\\-]+", value))


def _glob_match(pattern: str, value: str, *, case_insensitive: bool = False) -> bool:
    if pattern == "*":
        return True
    if not value:
        return False
    if case_insensitive:
        pattern = pattern.lower()
        value = value.lower()
    return fnmatch.fnmatchcase(value, pattern)


def is_sensitive_resource(tool: str, resource: str) -> str | None:
    if not resource or not (tool.startswith("files.") or tool.startswith("mcp_")):
        return None
    normalized = resource.replace("\\", "/").lower()
    base = normalized.rsplit("/", 1)[-1]
    for pattern in SENSITIVE_PATTERNS:
        if fnmatch.fnmatchcase(normalized, pattern) or fnmatch.fnmatchcase(
            base, pattern
        ):
            return pattern
    return None


@dataclass(frozen=True)
class Evaluation:
    control: Control | None
    dlp_mode: str
    rule_id: str | None = None
    rule_name: str | None = None
    guardrail: str | None = None

    def summary(self) -> dict:
        return {
            "action": self.control.action if self.control else None,
            "code": self.control.code if self.control else None,
            "dlp_mode": self.dlp_mode,
            "rule_id": self.rule_id,
            "rule_name": self.rule_name,
            "guardrail": self.guardrail,
        }


def evaluate_rules(
    db,
    *,
    tool: str,
    resource: str,
    agent_id: str | None,
    tainted: bool,
) -> Evaluation:
    sensitive = is_sensitive_resource(tool, resource)
    if sensitive:
        return Evaluation(
            control=Control(
                "BLOCK",
                "FIREWALL_SENSITIVE_PATH",
                "Hassas dosya veya anahtar deseni güvenlik duvarı tarafından engellendi.",
                95,
                "CRITICAL",
            ),
            dlp_mode="BLOCK",
            guardrail=sensitive,
        )

    rules = (
        db.query(FirewallRule)
        .filter(FirewallRule.enabled.is_(True))
        .order_by(
            FirewallRule.priority.asc(),
            FirewallRule.created.asc(),
            FirewallRule.id.asc(),
        )
        .all()
    )
    case_insensitive = os.name == "nt" and tool.startswith("files.")
    matched_control: Control | None = None
    matched_rule: FirewallRule | None = None
    matched_count = 0
    effective_dlp = "REDACT"

    for rule in rules:
        if rule.agent_id and rule.agent_id != agent_id:
            continue
        if rule.tainted_only and not tainted:
            continue
        if not _glob_match(rule.tool_pattern, tool):
            continue
        if not _glob_match(
            rule.resource_pattern, resource, case_insensitive=case_insensitive
        ):
            continue
        matched_count += 1
        rule_action = rule.action if rule.action in ORDER else "BLOCK"
        score = {"ALLOW": 0, "MONITOR": 35, "APPROVAL": 75, "BLOCK": 95}[rule_action]
        level = {
            "ALLOW": "LOW",
            "MONITOR": "MEDIUM",
            "APPROVAL": "HIGH",
            "BLOCK": "CRITICAL",
        }[rule_action]
        candidate = Control(
            rule_action,
            "FIREWALL_RULE",
            f"Güvenlik duvarı kuralı eşleşti: {rule.name}.",
            score,
            level,
        )
        if matched_control is None or ORDER.index(candidate.action) > ORDER.index(
            matched_control.action
        ):
            matched_control = candidate
            matched_rule = rule
        if rule.dlp_mode in DLP_STRICTNESS:
            if matched_count == 1:
                effective_dlp = rule.dlp_mode
            elif DLP_STRICTNESS[rule.dlp_mode] > DLP_STRICTNESS[effective_dlp]:
                effective_dlp = rule.dlp_mode

    if matched_count and matched_rule is not None:
        return Evaluation(
            control=matched_control,
            dlp_mode=effective_dlp,
            rule_id=matched_rule.id,
            rule_name=matched_rule.name,
        )
    return Evaluation(control=None, dlp_mode="REDACT")


@dataclass(frozen=True)
class Inspection:
    rule: Evaluation
    findings: dict[str, int]
    urls: list[str]
    dlp_blocked: bool
    risk: dict


def inspect_request(
    db, *, action, tool, resource, agent_id, taint, arguments, task, volume, scorer
):
    """Same policy path for admission and side-effect-free simulation."""
    rule = evaluate_rules(
        db, tool=tool, resource=resource, agent_id=agent_id, tainted=taint is not None
    )
    classification = action.tool.classification if action else ""
    floor = action.floor(volume) if action else volume
    for extra in (rule.control, taint_control(taint, classification)):
        if extra:
            floor = escalate(floor, extra)
    findings = inspect_payload((arguments, task))
    blocked = bool(
        findings
        and rule.dlp_mode != "OFF"
        and (rule.dlp_mode == "BLOCK" or has_high_confidence_secret(findings))
    )
    if blocked:
        floor = escalate(
            floor,
            Control(
                "BLOCK",
                "DLP_BLOCKED",
                "İstek içeriğinde hassas veri veya gizli anahtar tespit edildi.",
                95,
                "CRITICAL",
            ),
        )
    elif findings and rule.dlp_mode == "REDACT":
        floor = escalate(
            floor,
            Control(
                "APPROVAL",
                "DLP_REVIEW",
                "İstek içeriğinde hassas veri tespit edildi. Onay gerekli.",
                75,
                "HIGH",
            ),
        )
    urls = []
    if arguments and (tool.startswith("mcp_") or classification == "egress"):
        urls = scan_egress_urls(arguments)
        if urls:
            floor = escalate(
                floor,
                Control(
                    "BLOCK",
                    "SSRF_BLOCKED",
                    "İstek parametrelerinde güvensiz veya iç ağ adresi tespit edildi.",
                    95,
                    "CRITICAL",
                ),
            )
    return Inspection(
        rule, findings, urls, blocked, decide(action is not None, floor, scorer)
    )


def rule_view(rule: FirewallRule) -> dict:
    return {
        "id": rule.id,
        "name": rule.name,
        "priority": rule.priority,
        "enabled": rule.enabled,
        "tool_pattern": rule.tool_pattern,
        "resource_pattern": rule.resource_pattern,
        "agent_id": rule.agent_id,
        "tainted_only": rule.tainted_only,
        "action": rule.action,
        "dlp_mode": rule.dlp_mode,
        "created": rule.created,
        "updated": rule.updated,
    }


class RuleInput(Body):
    name: str = Field(min_length=2, max_length=80)
    priority: int = Field(default=100, ge=1, le=10000)
    enabled: bool = True
    tool_pattern: str = Field(default="*", min_length=1, max_length=80)
    resource_pattern: str = Field(default="*", min_length=1, max_length=120)
    agent_id: str | None = Field(default=None, pattern="^[a-f0-9]{32}$")
    tainted_only: bool = False
    action: Literal["ALLOW", "MONITOR", "APPROVAL", "BLOCK"]
    dlp_mode: Literal["OFF", "MONITOR", "REDACT", "BLOCK"] = "REDACT"


class ToggleInput(Body):
    enabled: bool


class EvaluateInput(Body):
    tool: str = Field(min_length=1, max_length=80)
    resource: str = Field(default="", max_length=120)
    agent_id: str | None = Field(default=None, pattern="^[a-f0-9]{32}$")
    tainted: bool = False
    severity: Literal["CLEAN", "UNTRUSTED", "INJECTION_SUSPECT"] = "CLEAN"
    review: bool = False
    sample_text: str = Field(default="", max_length=65536)


def _supervisor(request: Request, db=Depends(session)):
    from .auth import human

    actor = human(request, db)
    if actor.role not in ("admin", "reviewer", "auditor"):
        raise HTTPException(403, "Denetim yetkisi gerekli.")
    return actor


def ordered_rules(db):
    return (
        db.query(FirewallRule)
        .order_by(FirewallRule.priority, FirewallRule.created, FirewallRule.id)
        .all()
    )


def check_capacity(count):
    if count > MAX_RULES:
        raise HTTPException(422, f"Toplam kural sayısı {MAX_RULES} sınırını aşamaz.")


@router.get("/rules")
def list_rules(actor=Depends(_supervisor), db=Depends(session)):
    rules = ordered_rules(db)
    return {
        "rules": [rule_view(r) for r in rules],
        "guardrails": list(SENSITIVE_PATTERNS),
        "dlp_modes": list(DLP_MODES),
    }


@router.post("/rules")
def create_rule(data: RuleInput, actor=Depends(admin), db=Depends(session)):
    if not _valid_pattern(data.tool_pattern) or not _valid_pattern(
        data.resource_pattern
    ):
        raise HTTPException(422, "Geçersiz desen. En fazla 8 joker karakter kullanın.")
    lock(db)
    if db.query(FirewallRule.id).filter_by(name=data.name).first():
        raise HTTPException(409, "Bu isimde bir güvenlik duvarı kuralı zaten var.")
    check_capacity(db.query(FirewallRule).count() + 1)
    t = now()
    rule = FirewallRule(
        id=uid(),
        name=data.name,
        priority=data.priority,
        enabled=data.enabled,
        tool_pattern=data.tool_pattern,
        resource_pattern=data.resource_pattern,
        agent_id=data.agent_id,
        tainted_only=data.tainted_only,
        action=data.action,
        dlp_mode=data.dlp_mode,
        created=t,
        updated=t,
    )
    db.add(rule)
    # Invalidate pending work when a restrictive rule is introduced.
    if data.enabled and data.action in ("APPROVAL", "BLOCK"):
        for job in db.query(Job).filter(Job.stage.in_(("WAITING", "READY"))):
            if _glob_match(data.tool_pattern, (job.risk or {}).get("tool", "")):
                job.stage, job.code, job.updated = "CANCELLED", "POLICY_CHANGED", t
                if job.review == "PENDING":
                    job.review = "CANCELLED"
                audit(db, actor.user, "CANCELLED", job.id, code="POLICY_CHANGED")
    audit(db, actor.user, "FIREWALL_RULE_SAVED", rule.id, action=rule.action)
    db.commit()
    return rule_view(rule)


@router.post("/rules/{rule_id}/toggle")
def toggle_rule(
    rule_id: str, data: ToggleInput, actor=Depends(admin), db=Depends(session)
):
    lock(db)
    rule = db.get(FirewallRule, rule_id)
    if not rule:
        raise HTTPException(404, "Kural bulunamadı.")
    rule.enabled = data.enabled
    rule.updated = now()
    audit(db, actor.user, "FIREWALL_RULE_SAVED", rule.id, enabled=rule.enabled)
    db.commit()
    return rule_view(rule)


def _delete_rule(db, rule_id: str, actor):
    lock(db)
    rule = db.get(FirewallRule, rule_id)
    if not rule:
        raise HTTPException(404, "Kural bulunamadı.")
    db.delete(rule)
    audit(db, actor.user, "FIREWALL_RULE_DELETED", rule_id)
    db.commit()
    return {"deleted": True, "id": rule_id}


@router.post("/rules/{rule_id}/delete")
def delete_rule_post(rule_id: str, actor=Depends(admin), db=Depends(session)):
    return _delete_rule(db, rule_id, actor)


@router.delete("/rules/{rule_id}")
def delete_rule(rule_id: str, actor=Depends(admin), db=Depends(session)):
    return _delete_rule(db, rule_id, actor)


class RuleBundleInput(Body):
    schema_version: Literal["agentgate.firewall.v1"] = Field(alias="schema")
    mode: Literal["merge", "replace"] = "merge"
    exported: int | None = Field(default=None, ge=0)
    rules: list[RuleInput] = Field(min_length=1, max_length=MAX_RULES)


def rule_spec(rule):
    return {key: getattr(rule, key) for key in RuleInput.model_fields}


@router.get("/export")
def export_rules(actor=Depends(_supervisor), db=Depends(session)):
    rules = ordered_rules(db)
    bundle = {
        "schema": "agentgate.firewall.v1",
        "exported": now(),
        "rules": [rule_spec(r) for r in rules],
    }
    return Response(
        content=json.dumps(bundle, ensure_ascii=False, indent=2),
        media_type="application/json",
        headers={
            "Content-Disposition": 'attachment; filename="AgentGate-firewall-rules.json"'
        },
    )


@router.post("/import")
def import_rules(data: RuleBundleInput, actor=Depends(admin), db=Depends(session)):
    seen: set[str] = set()
    for item in data.rules:
        if not _valid_pattern(item.tool_pattern) or not _valid_pattern(
            item.resource_pattern
        ):
            raise HTTPException(
                422, "Geçersiz desen. En fazla 8 joker karakter kullanın."
            )
        if item.name in seen:
            raise HTTPException(422, f"Paket içinde yinelenen kural adı: {item.name}")
        seen.add(item.name)
    lock(db)
    t = now()
    if data.mode == "replace":
        db.query(FirewallRule).delete()
        existing: dict[str, FirewallRule] = {}
    else:
        existing = {r.name: r for r in db.query(FirewallRule).all()}
    check_capacity(len(seen.union(existing)))
    imported_restrictive: list[str] = []
    for item in data.rules:
        rule = existing.get(item.name)
        if rule is None:
            rule = FirewallRule(
                id=uid(),
                name=item.name,
                created=t,
                updated=t,
                priority=item.priority,
                enabled=item.enabled,
                tool_pattern=item.tool_pattern,
                resource_pattern=item.resource_pattern,
                agent_id=item.agent_id,
                tainted_only=item.tainted_only,
                action=item.action,
                dlp_mode=item.dlp_mode,
            )
            db.add(rule)
        else:
            rule.priority = item.priority
            rule.enabled = item.enabled
            rule.tool_pattern = item.tool_pattern
            rule.resource_pattern = item.resource_pattern
            rule.agent_id = item.agent_id
            rule.tainted_only = item.tainted_only
            rule.action = item.action
            rule.dlp_mode = item.dlp_mode
            rule.updated = t
        if item.enabled and item.action in ("APPROVAL", "BLOCK"):
            imported_restrictive.append(item.tool_pattern)
    if imported_restrictive:
        for job in db.query(Job).filter(Job.stage.in_(("WAITING", "READY"))):
            jtool = (job.risk or {}).get("tool", "")
            if any(_glob_match(pat, jtool) for pat in imported_restrictive):
                job.stage, job.code, job.updated = "CANCELLED", "POLICY_CHANGED", t
                if job.review == "PENDING":
                    job.review = "CANCELLED"
                audit(db, actor.user, "CANCELLED", job.id, code="POLICY_CHANGED")
    audit(
        db,
        actor.user,
        "FIREWALL_IMPORTED",
        "firewall",
        mode=data.mode,
        count=len(data.rules),
    )
    db.commit()
    return {"imported": len(data.rules), "mode": data.mode}


@router.post("/evaluate")
def dry_run(
    data: EvaluateInput,
    request: Request,
    actor=Depends(_supervisor),
    db=Depends(session),
):
    tool = request.app.state.registry.tools.get(data.tool)
    action = Action(tool, data.resource, "", data.review) if tool else None
    severity = (
        "UNTRUSTED" if data.tainted and data.severity == "CLEAN" else data.severity
    )
    taint = SessionTaint(severity=severity) if severity != "CLEAN" else None
    report = inspect_request(
        db,
        action=action,
        tool=data.tool,
        resource=data.resource,
        agent_id=data.agent_id,
        taint=taint,
        arguments=data.sample_text,
        task=None,
        volume=Control("ALLOW", "SIMULATED", "Simülasyonda kota uygulanmadı."),
        scorer=lambda: {"risk_level": "LOW", "risk_score": 0, "intervention": "ALLOW"},
    )
    return {
        "decision": report.risk["intervention"],
        "code": report.risk["reason_code"],
        "tool_minimum": tool.minimum.action if tool else "BLOCK",
        "rule": report.rule.summary(),
        "dlp_findings": report.findings,
        "injection_signals": scan_payload_injection(data.sample_text)
        if data.sample_text
        else [],
        "url_violations": report.urls,
    }


@router.get("/taints")
def list_taints(actor=Depends(_supervisor), db=Depends(session)):
    rows = db.query(SessionTaint).order_by(SessionTaint.updated.desc()).limit(100).all()
    return {"items": [taint_summary(row) for row in rows]}


@router.post("/taints/{session_id}/clear")
def clear_taint(session_id: str, actor=Depends(admin), db=Depends(session)):
    lock(db)
    row = db.get(SessionTaint, session_id)
    if not row:
        raise HTTPException(404, "Oturum kaydı bulunamadı.")
    db.delete(row)
    audit(db, actor.user, "TAINT_CLEARED", session_id[:32])
    db.commit()
    return {"cleared": True, "session": session_id}
