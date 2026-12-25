"""Read-only operating metrics. Exposes no model or connection credentials."""

import json
import math
from statistics import median
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import func

from .auth import admin, human, session
from .source import Orders
from .store import Event, Job, audit, lock, now

router = APIRouter(prefix="/v1")


@router.get("/operations")
def operations(request: Request, actor=Depends(admin), db=Depends(session)):
    current = now()
    jobs = db.query(Job).filter(Job.created >= current - 86400)
    elapsed = [
        r[0]
        for r in jobs.with_entities(Job.latency)
        .filter(Job.latency.isnot(None))
        .order_by(Job.created.desc())
        .limit(1000)
    ]
    elapsed.sort()
    last = db.query(func.max(Job.finished)).filter(Job.stage == "SUCCESS").scalar()
    stuck = jobs.filter(
        Job.stage.in_(("RUNNING", "PLANNING")), Job.created < current - 300
    ).count()
    unknown = jobs.filter(Job.stage == "UNKNOWN").count()
    failures = jobs.filter(Job.stage == "FAILED").count()
    codes = (
        jobs.with_entities(Job.code, func.count())
        .filter(Job.stage == "FAILED")
        .group_by(Job.code)
        .all()
    )
    receipts = (
        db.query(Event)
        .filter(Event.created >= current - 86400, Event.kind == "RECEIVED")
        .count()
    )
    return {
        "source": request.app.state.source.mode,
        "retry_at": request.app.state.source.guard.retry_at
        if type(request.app.state.source) is Orders
        else 0,
        "last_success": last,
        "stuck": stuck,
        "unknown": unknown,
        "failures": failures,
        "errors": dict(codes),
        "receipts": receipts,
        "samples": len(elapsed),
        "engine": db.get_bind().dialect.name,
        "p50": round(median(elapsed), 1) if elapsed else None,
        "p95": round(elapsed[math.ceil(0.95 * len(elapsed)) - 1], 1)
        if elapsed
        else None,
    }


@router.post("/requests/{job_id}/receipt")
def receipt(job_id: str, actor=Depends(human), db=Depends(session)):
    lock(db)
    job = db.get(Job, job_id)
    if not job or job.user != actor.user or job.stage != "SUCCESS":
        raise HTTPException(404, "İşlem bulunamadı.")
    if not db.query(Event).filter_by(ref=job.id, kind="RECEIVED").first():
        audit(db, actor.user, "RECEIVED", job.id)
        db.commit()
    return {"received": True}


def _cef_escape(value: object, *, header: bool = False) -> str:
    text = str(value if value is not None else "")
    text = text.replace("\\", "\\\\").replace("\r", " ").replace("\n", " ")
    if header:
        return text.replace("|", "\\|")
    return text.replace("=", "\\=")


_CEF_SEVERITY = {
    "FIREWALL_BLOCK": 8,
    "INJECTION_ALERT": 9,
    "DLP_ALERT": 8,
    "PAUSED": 7,
    "FAILED": 6,
    "REVIEW_REQUESTED": 5,
    "FIREWALL_REVISION": 4,
    "USER_DISABLED": 5,
    "AGENT_SUSPEND": 5,
}


@router.get("/audit/export")
def export_audit(
    format: Literal["jsonl", "cef"] = Query("jsonl"),
    since: int | None = Query(None, ge=0),
    before_id: int | None = Query(None, gt=0),
    after_id: int | None = Query(None, gt=0),
    limit: int = Query(1000, ge=1, le=5000),
    actor=Depends(human),
    db=Depends(session),
):
    if actor.role not in ("admin", "auditor"):
        raise HTTPException(403, "Denetim dışa aktarma yetkisi gerekli.")
    query = db.query(Event)
    if since is not None:
        query = query.filter(Event.created >= since)
    if before_id is not None:
        query = query.filter(Event.id < before_id)
    if after_id is not None:
        query = query.filter(Event.id > after_id)
    fetched = query.order_by(Event.id.desc()).limit(limit + 1).all()
    has_more = len(fetched) > limit
    rows = fetched[:limit]
    extra_headers = {}
    if has_more and rows:
        extra_headers["X-Next-Cursor"] = str(rows[-1].id)

    if format == "cef":
        lines = []
        for ev in rows:
            sev = _CEF_SEVERITY.get(ev.kind, 3)
            code = (ev.detail or {}).get("code", "")
            kind_hdr = _cef_escape(ev.kind, header=True)
            lines.append(
                f"CEF:0|AgentGate|AI-Firewall|0.6|{kind_hdr}|{kind_hdr}|{sev}|"
                f"rt={ev.created * 1000} "
                f"suser={_cef_escape(ev.actor)} "
                f"externalId={_cef_escape(ev.ref)} "
                f"msg={_cef_escape(code)}"
            )
        return Response(
            content="\n".join(lines) + ("\n" if lines else ""),
            media_type="text/plain; charset=utf-8",
            headers={
                "Content-Disposition": 'attachment; filename="AgentGate-audit.cef"',
                **extra_headers,
            },
        )

    lines = [
        json.dumps(
            {
                "id": ev.id,
                "created": ev.created,
                "actor": ev.actor,
                "kind": ev.kind,
                "ref": ev.ref,
                "detail": ev.detail or {},
            },
            ensure_ascii=False,
        )
        for ev in rows
    ]
    return Response(
        content="\n".join(lines) + ("\n" if lines else ""),
        media_type="application/x-ndjson",
        headers={
            "Content-Disposition": 'attachment; filename="AgentGate-audit.jsonl"',
            **extra_headers,
        },
    )
