
from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy.orm import Session
from app.core.dependencies import get_current_agent
from app.database.database import get_db
from app.database.models import Agent, Telemetry
from datetime import datetime
from app.services.behavior_feature_service import analyze_agent_behavior

router = APIRouter(prefix="/telemetry", tags=["Telemetry"])


@router.get("/")
def get_telemetry_records(
    limit: int = Query(default = 50, ge = 1, le = 100),
    offset: int = Query(default = 0, ge = 0),
    decision: str | None = Query(default = None),
    session_id: str | None = Query(default = None),
    action: str | None = Query(default = None),
    current_agent: Agent = Depends(get_current_agent),
    db: Session = Depends(get_db)
):
    query = db.query(Telemetry).filter(
        Telemetry.agent_id == current_agent.id
    )

    if decision is not None:
        decision = decision.strip().upper()

        if decision not in ["ALLOW", "DENY"]:
            raise HTTPException(
                status_code=400,
                detail="Decision must be ALLOW or DENY."
            )

        query = query.filter(Telemetry.decision == decision)

    if session_id is not None:
        query = query.filter(
            Telemetry.session_id == session_id
        )

    if action is not None:
        query = query.filter(
            Telemetry.action == action.strip().lower()
        )

    records = (
        query
        .order_by(Telemetry.timestamp.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )

    return {
        "agent_id": current_agent.id,
        "total_returned": len(records),
        "limit": limit,
        "offset": offset,
        "filters": {
            "decision": decision,
            "session_id": session_id,
            "action": action
        },
        "records": [
            {
                "id": record.id,
                "agent_id": record.agent_id,
                "session_id": record.session_id,
                "action": record.action,
                "resource": record.resource,
                "decision": record.decision,
                "final_decision": record.final_decision,
                "risk": record.risk,
                "review": record.review,
                "execution_status": record.execution_status,
                "execution_time_ms": record.execution_time_ms,
                "error_type": record.error_type,
                "reason": record.reason,
                "timestamp": record.timestamp,
                "latency_ms": record.latency_ms,
                "context": record.context
            }
            for record in records
        ]
    }

@router.get("/behavior")
def get_agent_behavior(
    session_id: str | None = Query(default=None),
    start_time: datetime | None = Query(default=None),
    end_time: datetime | None = Query(default=None),
    current_agent: Agent = Depends(get_current_agent),
    db: Session = Depends(get_db)
):
    if start_time and end_time and start_time > end_time:
        raise HTTPException(
            status_code=400,
            detail="start_time cannot be later than end_time."
        )

    features = analyze_agent_behavior(
        db=db,
        agent_id=current_agent.id,
        session_id=session_id,
        start_time=start_time,
        end_time=end_time
    )

    return {
        "agent_id": current_agent.id,
        "session_id": session_id,
        "features": features
    }
