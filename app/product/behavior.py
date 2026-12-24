"""Only pre-decision aggregates are features. No personal data is used for fitting."""

from statistics import median

from sqlalchemy import case, func, text

from app.services.decisions import Control

from .store import Job

FEATURES = (
    "calls_60",
    "calls_600",
    "distinct_600",
    "denied_600",
    "errors_600",
    "session_calls",
)
RESERVED = ("PLANNING", "RUNNING", "WAITING", "READY", "SUCCESS", "UNKNOWN")


# One PostgreSQL round trip for the same windows as the SQLite implementation.
# Time/actor and limits are bound separately from the query text.
WINDOWS = text("""
WITH recent AS (
 SELECT created, target, stage, agent, session, decision FROM jobs
 WHERE "user"=:owner AND created>:short AND id<>:skip
 ORDER BY created DESC, id DESC LIMIT 1001
), previous AS (
 SELECT created FROM jobs WHERE "user"=:owner AND created<=:short AND created>:week
 ORDER BY created DESC LIMIT 1000
), bins AS (
 SELECT count(*) AS calls FROM previous GROUP BY ((:instant-1-created)/600)
), history AS (
 SELECT count(*) AS daily, count(*) FILTER (WHERE created>:hour) AS hourly
 FROM jobs WHERE "user"=:owner AND created>:day AND id<>:skip
)
SELECT
 (SELECT daily FROM history) AS calls_86400,
 (SELECT hourly FROM history) AS calls_3600,
 (SELECT array_agg(calls) FROM bins) AS periods,
 count(*) AS calls_600,
 count(*) FILTER (WHERE created>:minute) AS calls_60,
 count(*) FILTER (WHERE agent=:agent) AS agent_calls,
 count(*) FILTER (WHERE session=:session) AS session_calls,
 count(*) FILTER (WHERE decision='BLOCK') AS denied_600,
 count(*) FILTER (WHERE stage='FAILED') AS errors_600,
 array_agg(DISTINCT target) FILTER (WHERE stage IN ('PLANNING','RUNNING','WAITING','READY','SUCCESS','UNKNOWN')) AS targets
FROM recent
""")


def pg_windows(db, user_id, agent_id, target, session, t, exclude):
    values = dict(
        db.execute(
            WINDOWS,
            dict(
                owner=user_id,
                skip=exclude or "",
                agent=agent_id,
                session=session,
                minute=t - 60,
                short=t - 600,
                hour=t - 3600,
                day=t - 86400,
                week=t - 7 * 86400,
                instant=t,
            ),
        )
        .mappings()
        .one()
    )
    bins = values.pop("periods") or []
    seen = set(values.pop("targets") or [])
    typical = median(bins) if len(bins) >= 6 else None
    return dict(
        **values,
        active_periods=len(bins),
        usual_calls=typical,
        unusual_volume=typical is not None
        and values["calls_600"] + 1 >= max(8, 3 * typical),
        distinct_600=len(seen | {target}),
        new_target=target not in seen,
    )


def measure(db, user_id, agent_id, target, session, t, exclude=None):
    if db.get_bind().dialect.name == "postgresql":
        return pg_windows(db, user_id, agent_id, target, session, t, exclude)
    # A user owns each worker. Changing worker or logging in again cannot reset usage.
    query = db.query(Job).filter(Job.user == user_id, Job.created > t - 600)
    if exclude:
        query = query.filter(Job.id != exclude)
    rows = (
        query.with_entities(
            Job.created, Job.target, Job.stage, Job.agent, Job.session, Job.decision
        )
        .order_by(Job.created.desc(), Job.id.desc())
        .limit(1001)
        .all()
    )
    history = db.query(
        func.count(), func.sum(case((Job.created > t - 3600, 1), else_=0))
    ).filter(Job.user == user_id, Job.created > t - 86400)
    if exclude:
        history = history.filter(Job.id != exclude)
    daily, hourly = history.one()
    # Compare a rolling ten-minute window with earlier active ten-minute periods.
    # Restrict to one user's last 1,000 earlier calls. Never change policy from this signal.
    previous = (
        db.query(Job.created)
        .filter(
            Job.user == user_id, Job.created <= t - 600, Job.created > t - 7 * 86400
        )
        .order_by(Job.created.desc())
        .limit(1000)
        .subquery()
    )
    window = ((t - 1 - previous.c.created) // 600).label("window_no")
    bins = [n for _, n in db.query(window, func.count()).group_by("window_no")]
    typical = median(bins) if len(bins) >= 6 else None
    seen = {r.target for r in rows if r.stage in RESERVED}
    return {
        "active_periods": len(bins),
        "usual_calls": typical,
        "unusual_volume": typical is not None and len(rows) + 1 >= max(8, 3 * typical),
        "calls_60": sum(r.created > t - 60 for r in rows),
        "calls_600": len(rows),
        "calls_3600": hourly or 0,
        "calls_86400": daily,
        "agent_calls": sum(r.agent == agent_id for r in rows),
        "session_calls": sum(r.session == session for r in rows),
        "distinct_600": len(seen | {target}),
        "denied_600": sum(r.decision == "BLOCK" for r in rows),
        "errors_600": sum(r.stage == "FAILED" for r in rows),
        "new_target": target not in seen,
    }


def control(features, policy):
    if features["calls_600"] >= policy.max_calls:
        return Control(
            "BLOCK", "RATE_LIMIT", "On dakikalık istek sınırı doldu.", 95, "CRITICAL"
        )
    if features["distinct_600"] > policy.max_orders:
        return Control(
            "BLOCK", "ORDER_LIMIT", "Sipariş erişim sınırı doldu.", 95, "CRITICAL"
        )
    if features["distinct_600"] >= policy.review_at:
        return Control(
            "APPROVAL",
            "VOLUME_REVIEW",
            "Yoğun erişim için ikinci kişi onayı gerekli.",
            75,
            "HIGH",
        )
    if features["distinct_600"] >= policy.monitor_at:
        return Control(
            "MONITOR",
            "VOLUME_MONITOR",
            "Yoğun sipariş erişimi izlemeye alındı.",
            35,
            "MEDIUM",
        )
    return Control("ALLOW", "PERMITTED", "Atama, yetki ve kota doğrulandı.")


def baseline(features):
    monitor = features["calls_600"] >= 5 and features["denied_600"] >= 3
    return {
        "risk_level": "MEDIUM" if monitor else "LOW",
        "risk_score": 35 if monitor else 0,
        "intervention": "MONITOR" if monitor else "ALLOW",
    }


def vector(features):
    return [features[name] for name in FEATURES]
