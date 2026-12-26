"""Bounded, role-restricted activity views. Never include prompts, tokens or order contents."""

import json
import os
import re
from bisect import bisect_right
from datetime import datetime, time, timedelta, timezone
from itertools import pairwise
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import JSON, Column, ForeignKey, Integer, String, func

from .auth import Body, human, session
from .gateway import summary
from .store import Base, Event, Installation, Job, User, Worker, now

router = APIRouter(prefix="/v1")
DEFAULT_TZ = timezone(timedelta(hours=3))
DAY = 86400
KINDS = (
    "REVIEW_REQUESTED",
    "FAILED",
    "PAUSED",
    "USER_DISABLED",
    "AGENT_SUSPEND",
    "UNKNOWN",
    "RISK_ALERT",
    "DLP_ALERT",
    "INJECTION_ALERT",
    "FIREWALL_BLOCK",
    "TAINT_CLEARED",
    "RESTORED",
)


def configured_tz():
    spec = os.getenv("AGENTGATE_TZ", "").strip()
    if not spec:
        return DEFAULT_TZ, "UTC+03:00"
    if spec.upper() == "UTC":
        return timezone.utc, "UTC"
    match = re.fullmatch(r"(?:UTC)?([+-])(\d{2}):(\d{2})", spec, re.IGNORECASE)
    if match:
        sign = 1 if match.group(1) == "+" else -1
        hours, minutes = int(match.group(2)), int(match.group(3))
        if hours <= 14 and minutes < 60:
            delta = timedelta(hours=hours, minutes=minutes) * sign
            label = f"UTC{match.group(1)}{hours:02d}:{minutes:02d}"
            return timezone(delta), label
        raise ValueError("Geçersiz AGENTGATE_TZ ofseti.")
    try:
        tz = ZoneInfo(spec)
    except ZoneInfoNotFoundError:
        raise ValueError("Geçersiz AGENTGATE_TZ saat dilimi.") from None
    return tz, spec


class DailyReport(Base):
    __tablename__ = "daily_reports"
    day = Column(String(10), primary_key=True)
    created = Column(Integer, nullable=False)
    payload = Column(JSON, nullable=False)


class AlertRead(Base):
    __tablename__ = "alert_reads"
    user = Column(ForeignKey("users.id"), primary_key=True)
    cursor = Column(Integer, nullable=False)


def supervisor(actor=Depends(human)):
    if actor.role not in ("admin", "auditor", "reviewer"):
        raise HTTPException(403, "Denetim yetkisi gerekli.")
    return actor


def _day_boundaries(t, count, tz):
    """Local midnights ending with today's, including 23/25-hour days."""
    today = datetime.fromtimestamp(t, tz).date()
    # Two dates can map to the same instant if the zone skipped an entire day.
    return sorted(
        {
            int(datetime.combine(today - timedelta(days=i), time.min, tz).timestamp())
            for i in range(count)
        }
    )


def day_start(t):
    tz, _ = configured_tz()
    return _day_boundaries(t, 1, tz)[0]


def day_name(t):
    tz, _ = configured_tz()
    return datetime.fromtimestamp(t, tz).date().isoformat()


def report(db, start, end):
    _, tz_label = configured_tz()
    q = db.query(Job).filter(Job.created >= start, Job.created < end)

    def groups(key):
        return dict(q.with_entities(key, func.count()).group_by(key).all())

    decisions = groups(Job.decision)
    return {
        "from": start,
        "until": end,
        "timezone": tz_label,
        "requests": sum(decisions.values()),
        "decisions": decisions,
        "stages": groups(Job.stage),
        "reasons": groups(Job.code),
        "agents": q.with_entities(func.count(func.distinct(Job.agent))).scalar(),
        "users": q.with_entities(func.count(func.distinct(Job.user))).scalar(),
        "labels": dict(
            q.with_entities(Job.label, func.count())
            .filter(Job.label.isnot(None))
            .group_by(Job.label)
            .all()
        ),
    }


def generate_daily(db, t):
    # Allow outstanding five-minute reviews to expire before freezing the snapshot.
    tz, _ = configured_tz()
    boundaries = _day_boundaries(t - 360, 8, tz)
    first = db.query(func.min(Event.created)).filter(Event.kind == "INSTALL").scalar()
    # The original audit event can age out while the installation remains active.
    if first is None and db.get(Installation, 1) is None:
        return
    days = {
        r[0]
        for r in db.query(DailyReport.day).filter(
            DailyReport.day >= day_name(boundaries[0])
        )
    }
    for start, end in pairwise(boundaries):
        if first is not None and end <= first:
            continue
        key = day_name(start)
        if key not in days:
            db.add(DailyReport(day=key, created=t, payload=report(db, start, end)))


@router.get("/insights/reports")
def reports(actor=Depends(supervisor), db=Depends(session)):
    t = now()
    items = [
        {"day": x.day, "created": x.created, **x.payload}
        for x in db.query(DailyReport).order_by(DailyReport.day.desc()).limit(30)
    ]
    return {
        "today": {"day": day_name(t), **report(db, day_start(t), t + 1)},
        "archive": items,
    }


@router.get("/insights/download")
def download(actor=Depends(supervisor), db=Depends(session)):
    data = reports(actor, db)
    return Response(
        content=json.dumps(data, ensure_ascii=False, indent=2),
        media_type="application/json",
        headers={
            "Content-Disposition": 'attachment; filename="AgentGate-'
            + data["today"]["day"]
            + '.json"'
        },
    )


@router.get("/insights/alerts")
def alerts(after: int = Query(0, ge=0), actor=Depends(supervisor), db=Depends(session)):
    seen = db.get(AlertRead, actor.user)
    cursor = seen.cursor if seen else 0
    q = db.query(Event).filter(Event.kind.in_(KINDS), Event.created >= now() - 7 * DAY)
    items = [
        {
            "id": e.id,
            "kind": e.kind,
            "time": e.created,
            "ref": e.ref
            if e.kind in ("RISK_ALERT", "REVIEW_REQUESTED", "FAILED", "UNKNOWN")
            else None,
            "code": e.detail.get("code"),
            "actor": e.actor,
        }
        for e in q.filter(Event.id > after).order_by(Event.id.desc()).limit(50)
    ]
    return {
        "items": items,
        "cursor": cursor,
        "unread": q.filter(Event.id > cursor).count(),
    }


class Seen(Body):
    cursor: int


@router.post("/insights/ack")
def acknowledge(data: Seen, actor=Depends(supervisor), db=Depends(session)):
    evt = db.get(Event, data.cursor)
    if not evt or evt.kind not in KINDS:
        raise HTTPException(404, "Bildirim bulunamadı.")
    row = db.get(AlertRead, actor.user)
    if not row:
        row = AlertRead(user=actor.user, cursor=0)
        db.add(row)
    row.cursor = max(row.cursor, data.cursor)
    db.commit()
    return {"cursor": row.cursor}


@router.get("/insights/activity")
def activity(
    agent: str | None = Query(None, pattern="^[0-9a-f]{32}$"),
    user: str | None = Query(None, pattern="^[0-9a-f]{32}$"),
    hours: int = Query(24, ge=1, le=168),
    actor=Depends(supervisor),
    db=Depends(session),
):
    t = now()
    tz, tz_label = configured_tz()
    bucket = 3600 if hours <= 24 else DAY
    if bucket == 3600:
        start = (t // bucket - hours + 1) * bucket
        boundaries = range(start, t + 1, bucket)
    else:
        boundaries = _day_boundaries(t, (hours + 23) // 24, tz)
        start = boundaries[0]
    q = db.query(Job).filter(Job.created >= start, Job.created <= t)
    if agent:
        q = q.filter(Job.agent == agent)
    if user:
        q = q.filter(Job.user == user)
    bars = [
        {
            "time": i,
            "local_time": datetime.fromtimestamp(i, tz).isoformat(timespec="minutes"),
            "ALLOW": 0,
            "BLOCK": 0,
            "MONITOR": 0,
            "APPROVAL": 0,
        }
        for i in boundaries
    ]
    if bucket == 3600:
        groups = q.with_entities(
            (Job.created // bucket).label("period"), Job.decision, func.count()
        ).group_by("period", Job.decision)
        for block, decision, total in groups:
            idx = int(block) - start // bucket
            if 0 <= idx < len(bars):
                bars[idx][decision] = total
    else:
        for created, decision in q.with_entities(Job.created, Job.decision):
            idx = bisect_right(boundaries, created) - 1
            if 0 <= idx < len(bars):
                bars[idx][decision] += 1
    counts = (
        q.with_entities(Job.agent, Job.user, func.count().label("amount"))
        .group_by(Job.agent, Job.user)
        .order_by(func.count().desc())
        .limit(100)
    )
    agents = {a.id: a.name for a in db.query(Worker).order_by(Worker.name).limit(200)}
    people = {
        u.id: u.name
        for u in db.query(User).filter_by(role="support").order_by(User.name).limit(200)
    }
    profile = [{"agent": a, "user": u, "count": n} for a, u, n in counts]
    latest = q.order_by(Job.created.desc(), Job.id.desc()).limit(40)
    return {
        "bars": bars,
        "bucket": bucket,
        "profiles": profile,
        "agents": agents,
        "people": people,
        "jobs": [summary(j) for j in latest],
        "current": t,
        "current_local": datetime.fromtimestamp(t, tz).isoformat(timespec="minutes"),
        "timezone": tz_label,
        "paused": db.get(Installation, 1).paused,
        "reasons": dict(
            q.with_entities(Job.code, func.count()).group_by(Job.code).all()
        ),
    }
