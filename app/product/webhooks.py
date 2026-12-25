"""Outbound webhook notifications with SSRF guard and HMAC-SHA256 signing."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field
from sqlalchemy import event
from sqlalchemy.orm import Session, sessionmaker

from .auth import Body, admin, session
from .inspector import _INTERNAL_HOSTS, _INTERNAL_SUFFIXES, _is_internal_ip
from .store import WEBHOOK_KINDS, Webhook, audit, lock, now, uid

router = APIRouter(prefix="/v1/webhooks")
MAX_WEBHOOKS = 20
WEBHOOK_EVENTS = tuple(sorted(WEBHOOK_KINDS))
_SAFE_DETAIL_KEYS = frozenset(
    {
        "code",
        "tool",
        "action",
        "operation",
        "changed",
        "cancelled",
        "source",
        "signals",
        "count",
    }
)
_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="ag-webhook")
_LISTENERS_INSTALLED = False
_LISTENERS_LOCK = threading.Lock()


def validate_webhook_url(url: str) -> str:
    raw = (url or "").strip()
    if not raw or len(raw) > 500:
        raise ValueError("Geçerli bir webhook adresi girin.")
    parsed = urlsplit(raw)
    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").lower().rstrip(".")
    if not host or parsed.username is not None or parsed.password is not None or parsed.fragment:
        raise ValueError("Webhook adresi kimlik bilgisi veya parça içermemelidir.")
    allow_local = os.getenv("AGENTGATE_ALLOW_LOCAL_WEBHOOKS") == "1"
    is_loopback = host in ("127.0.0.1", "localhost", "::1")
    if is_loopback and allow_local:
        if scheme not in ("http", "https"):
            raise ValueError("Webhook adresi http veya https olmalıdır.")
        return raw
    if scheme != "https":
        raise ValueError("Webhook adresi HTTPS olmalıdır.")
    if (
        host in _INTERNAL_HOSTS
        or any(host.endswith(suffix) for suffix in _INTERNAL_SUFFIXES)
        or _is_internal_ip(host)
    ):
        raise ValueError("İç ağ veya metadata webhook adresleri engellenir.")
    return raw


def sign_payload(secret: str, body: bytes) -> str:
    digest = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def build_payload(ev: dict) -> dict:
    detail = ev.get("detail") or {}
    safe_detail = {}
    for key, val in detail.items():
        if key not in _SAFE_DETAIL_KEYS:
            continue
        if isinstance(val, (int, float, bool)) or (
            isinstance(val, str) and len(val) <= 120
        ):
            safe_detail[key] = val
        elif isinstance(val, list) and all(
            isinstance(item, str) and len(item) <= 40 for item in val
        ):
            safe_detail[key] = val[:12]
    kind = str(ev.get("kind", ""))
    code = safe_detail.get("code", "")
    text = f"[AgentGate] {kind}" + (f" ({code})" if code else "")
    return {
        "schema": "agentgate.webhook.v1",
        "event": kind,
        "created": ev.get("created", now()),
        "actor": str(ev.get("actor", ""))[:64],
        "ref": str(ev.get("ref", ""))[:64],
        "detail": safe_detail,
        "text": text,
    }


def _deliver_one(
    sessions_factory,
    webhook_id: str,
    url: str,
    secret: str | None,
    payload: dict,
) -> tuple[int | None, str | None]:
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if secret:
        headers["X-AgentGate-Signature"] = sign_payload(secret, body)
    status_code: int | None = None
    error_text: str | None = None
    try:
        safe_url = validate_webhook_url(url)
    except ValueError:
        error_text = "Hedef politikası reddetti."
        safe_url = None
    if safe_url is not None:
        try:
            with httpx.Client(
                timeout=3.0, trust_env=False, follow_redirects=False
            ) as client:
                resp = client.post(safe_url, content=body, headers=headers)
                status_code = resp.status_code
                if 300 <= resp.status_code < 400:
                    error_text = f"HTTP {resp.status_code} (yönlendirme reddedildi)"
                elif not (200 <= resp.status_code < 300):
                    error_text = f"HTTP {resp.status_code}"
        except httpx.HTTPError as exc:
            error_text = type(exc).__name__[:120]
    try:
        with sessions_factory() as db:
            hook = db.get(Webhook, webhook_id)
            if hook is not None:
                hook.last_status = status_code
                hook.last_error = error_text
                hook.last_sent = now()
                db.commit()
    except Exception:
        pass
    return status_code, error_text


def dispatch_queued(bind, queued: list[dict]) -> None:
    if not queued:
        return
    try:
        factory = sessionmaker(bind=bind, expire_on_commit=False)
        with factory() as db:
            hooks = db.query(Webhook).filter(Webhook.enabled.is_(True)).all()
        if not hooks:
            return
        targets = []
        for ev in queued:
            kind = ev.get("kind")
            payload = build_payload(ev)
            for hook in hooks:
                if kind in (hook.events or []):
                    targets.append((hook.id, hook.url, hook.secret, payload))
        for wid, url, secret, payload in targets:
            _EXECUTOR.submit(_deliver_one, factory, wid, url, secret, payload)
    except Exception:
        pass


def _after_commit(db_session: Session):
    queued = db_session.info.pop("webhook_queue", None)
    if not queued:
        return
    try:
        bind = db_session.get_bind()
    except Exception:
        return
    dispatch_queued(bind, queued)


def _after_rollback(db_session: Session):
    db_session.info.pop("webhook_queue", None)


def install_listeners() -> None:
    global _LISTENERS_INSTALLED
    if _LISTENERS_INSTALLED:
        return
    with _LISTENERS_LOCK:
        if not _LISTENERS_INSTALLED:
            event.listen(Session, "after_commit", _after_commit)
            event.listen(Session, "after_rollback", _after_rollback)
            _LISTENERS_INSTALLED = True


def webhook_view(hook: Webhook) -> dict:
    return {
        "id": hook.id,
        "name": hook.name,
        "url": hook.url,
        "has_secret": bool(hook.secret),
        "events": list(hook.events or []),
        "enabled": hook.enabled,
        "created": hook.created,
        "last_status": hook.last_status,
        "last_error": hook.last_error,
        "last_sent": hook.last_sent,
    }


class WebhookInput(Body):
    name: str = Field(min_length=2, max_length=80)
    url: str = Field(min_length=8, max_length=500)
    secret: str | None = Field(default=None, max_length=128)
    events: list[str] = Field(min_length=1, max_length=len(WEBHOOK_EVENTS))
    enabled: bool = True


class WebhookToggleInput(Body):
    enabled: bool


@router.get("")
def list_webhooks(actor=Depends(admin), db=Depends(session)):
    rows = db.query(Webhook).order_by(Webhook.created.desc()).limit(MAX_WEBHOOKS).all()
    return {
        "items": [webhook_view(h) for h in rows],
        "events": list(WEBHOOK_EVENTS),
    }


@router.post("")
def create_webhook(data: WebhookInput, actor=Depends(admin), db=Depends(session)):
    try:
        safe_url = validate_webhook_url(data.url)
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    selected = sorted(set(data.events))
    if not selected or any(ev not in WEBHOOK_KINDS for ev in selected):
        raise HTTPException(422, "Geçersiz bildirim olayı seçildi.")
    lock(db)
    if db.query(Webhook.id).filter_by(name=data.name).first():
        raise HTTPException(409, "Bu isimde bir webhook zaten var.")
    if db.query(Webhook).count() >= MAX_WEBHOOKS:
        raise HTTPException(422, f"En fazla {MAX_WEBHOOKS} webhook tanımlanabilir.")
    hook = Webhook(
        id=uid(),
        name=data.name,
        url=safe_url,
        secret=data.secret or None,
        events=selected,
        enabled=data.enabled,
        created=now(),
    )
    db.add(hook)
    audit(db, actor.user, "WEBHOOK_SAVED", hook.id, action="CREATE")
    db.commit()
    return webhook_view(hook)


@router.post("/{wid}/toggle")
def toggle_webhook(
    wid: str, data: WebhookToggleInput, actor=Depends(admin), db=Depends(session)
):
    lock(db)
    hook = db.get(Webhook, wid)
    if not hook:
        raise HTTPException(404, "Webhook bulunamadı.")
    hook.enabled = data.enabled
    audit(db, actor.user, "WEBHOOK_SAVED", hook.id, action="TOGGLE")
    db.commit()
    return webhook_view(hook)


@router.post("/{wid}/test")
def test_webhook(wid: str, actor=Depends(admin), db=Depends(session)):
    hook = db.get(Webhook, wid)
    if not hook:
        raise HTTPException(404, "Webhook bulunamadı.")
    try:
        safe_url = validate_webhook_url(hook.url)
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    factory = sessionmaker(bind=db.get_bind(), expire_on_commit=False)
    payload = build_payload(
        {
            "kind": "WEBHOOK_TEST",
            "created": now(),
            "actor": actor.user,
            "ref": wid,
            "detail": {"code": "PING"},
        }
    )
    status_code, error_text = _deliver_one(
        factory, hook.id, safe_url, hook.secret, payload
    )
    return {
        "ok": status_code is not None and 200 <= status_code < 300,
        "status": status_code,
        "error": error_text,
    }


@router.post("/{wid}/delete")
def delete_webhook(wid: str, actor=Depends(admin), db=Depends(session)):
    lock(db)
    hook = db.get(Webhook, wid)
    if not hook:
        raise HTTPException(404, "Webhook bulunamadı.")
    db.delete(hook)
    audit(db, actor.user, "WEBHOOK_DELETED", wid)
    db.commit()
    return {"deleted": True, "id": wid}
