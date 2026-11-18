from sqlalchemy.orm import Session
from app.database.models import Telemetry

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