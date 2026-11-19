from sqlalchemy.orm import Session
from app.database.models import Telemetry
from datetime import datetime

def create_telemetry(
        db: Session,
        agent_id: int,
        session_id: str | None,
        action: str,
        resource: str,
        decision: str,
        reason: str | None = None,
        latency_ms: float | None = None,
        context: dict | None = None
):
    telemetry_record = Telemetry(
        agent_id = agent_id,
        session_id = session_id,
        action = action,
        resource = resource,
        decision = decision,
        reason = reason,
        latency_ms = latency_ms,
        context = context
    )

    db.add(telemetry_record)
    db.commit()
    db.refresh(telemetry_record)

    return telemetry_record

def get_telemetry_for_analysis(
        db: Session,
        agent_id: int,
        session_id: str | None = None,
        start_time: datetime | None = None,
        end_time: datetime | None = None
):
    query = db.query(Telemetry).filter(
        Telemetry.agent_id == agent_id
    )

    if session_id is not None:
        query = query.filter(
            Telemetry.session_id == session_id
        )

    if start_time is not None:
        query = query.filter(
            Telemetry.timestamp >= start_time
        )

    if end_time is not None:
        query = query.filter(
            Telemetry.timestamp <= end_time
        )

    records = (
        query
        .order_by(Telemetry.timestamp.asc())
        .all()
    )

    return records