import time
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.core.dependencies import get_current_agent
from app.core.policy_engine import evaluate_policy
from app.database.database import get_db
from app.database.models import Agent
from app.schemas.gateway import GatewayRequest
from app.services.telemetry_service import create_telemetry

router = APIRouter(
    prefix = "/gateway",
    tags = ["Gateway"]
)

@router.post("/request")
def handle_gateway_request(
    request: GatewayRequest,
    current_agent: Agent = Depends(get_current_agent),
    db: Session = Depends(get_db)
):
    start_time = time.perf_counter()
    
    policy_result = evaluate_policy(
        role = current_agent.role,
        action = request.action,
        resource = request.resource
    )

    latency_ms = (time.perf_counter() - start_time) * 1000

    # Her karar için telemetri kaydı oluşturur.
    try:
        create_telemetry(
            db = db,
            agent_id = current_agent.id,
            session_id = request.session_id,
            action = request.action,
            resource = request.resource,
            decision = policy_result["decision"],
            reason = policy_result["reason"],
            latency_ms = latency_ms,
            context = request.context
        )
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code = 500,
            detail = "Telemetry record could not be saved."
        )

    # Politika motoru DENY verdiyse istegi durdur.
    if policy_result["decision"] == "DENY":
        raise HTTPException(
            status_code = 403,
            detail = {
                "decision": "DENY",
                "reason": policy_result["reason"]
            }
        )

    # Yetki verildiyse Gateway basarili yanit doner.
    return{
        "message": "Gateway request authorized successfully",
        "decision": policy_result["decision"],
        "agent_id": current_agent.id,
        "agent_name": current_agent.name,
        "agent_role": current_agent.role,
        "action": request.action,
        "resource": request.resource,
        "context": request.context,
        "session_id": request.session_id
    }