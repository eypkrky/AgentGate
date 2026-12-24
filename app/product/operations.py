"""Read-only operating metrics. Exposes no model or connection credentials."""

import math
from statistics import median

from fastapi import APIRouter, Depends, HTTPException, Request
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
