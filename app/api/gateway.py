"""HTTP translation for the legacy gateway and panel."""

import time
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_agent
from app.core.policy_engine import check_request
from app.database.database import get_db
from app.database.models import Agent
from app.schemas.gateway import GatewayRequest
from app.services.behavior_feature_service import analyze_agent_behavior
from app.services.decisions import decide, required_control
from app.services.risk_adapter import calculate_risk_score
from app.services.telemetry_service import create_telemetry
from app.services.tool_service import execute_tool

router = APIRouter(prefix="/gateway", tags=["Gateway"])


@router.post("/request")
def handle_gateway_request(
    request: GatewayRequest,
    current_agent: Agent = Depends(get_current_agent),
    db: Session = Depends(get_db),
):
    result = process_request(request, current_agent, db)
    status = {"BLOCK": 403, "APPROVAL": 202}.get(result["final_decision"])
    if status:
        raise HTTPException(status, result)
    return result


def process_request(request, agent, db):
    start = time.perf_counter()
    resource = request.resource.strip().lower()
    action = request.action.strip().lower()
    count = request.context.get("count", 1)
    if resource in ("orders", "customers") and (
        type(count) is not int or not 1 <= count <= 1000
    ):
        raise HTTPException(422, "Kayıt sayısı 1 ile 1000 arasında olmalı.")
    policy = check_request(db, agent, request)

    def evaluate():
        features = analyze_agent_behavior(
            db=db,
            agent_id=agent.id,
            start_time=datetime.now(UTC) - timedelta(hours=24),
        )
        if resource in ("orders", "customers"):
            features["request"] = {
                "agent_id": agent.id,
                "role": agent.role,
                "session_id": request.session_id,
                "action": action,
                "resource": resource,
                "count": count,
            }
        return calculate_risk_score(features)

    risk = decide(
        policy["decision"] == "ALLOW", required_control(resource, count), evaluate
    )
    decision = risk["intervention"]
    allowed = decision in ("ALLOW", "MONITOR")
    # Only persist bounded, non-secret metadata, never the raw task or a client-supplied role.
    context = {"role": agent.role}
    if resource in ("orders", "customers"):
        context["count"] = count
    try:
        record = create_telemetry(
            db=db,
            agent_id=agent.id,
            session_id=request.session_id,
            action=action,
            resource=resource,
            decision=policy["decision"],
            final_decision=decision,
            risk=risk,
            reason=risk["explanation"],
            latency_ms=(time.perf_counter() - start) * 1000,
            context=context,
            execution_status="RUNNING" if allowed else "NOT_EXECUTED",
        )
    except Exception:
        db.rollback()
        raise HTTPException(503, "İşlem kaydedilemedi.")
    response = {
        "event_id": record.id,
        "policy_reason": policy["reason"],
        "decision": policy["decision"],
        "policy_decision": policy["decision"],
        "final_decision": decision,
        "risk": risk,
        "reason": record.reason,
        "agent_id": agent.id,
        "agent_name": agent.name,
        "agent_role": agent.role,
        "action": action,
        "resource": resource,
        "context": context,
        "session_id": request.session_id,
        "execution_status": record.execution_status,
    }
    if not allowed:
        return response
    started = time.perf_counter()
    try:
        tool = execute_tool(action, resource, request.context)
    except Exception as error:
        tool = {"status": "FAILED", "error": "Araç çalıştırılamadı."}
        record.error_type = type(error).__name__
    record.execution_status = tool["status"]
    record.execution_time_ms = (time.perf_counter() - started) * 1000
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(503, "İşlem sonucu kaydedilemedi.")
    return {
        **response,
        "message": "Gateway request processed successfully",
        "execution": tool,
        "execution_status": tool["status"],
        "execution_time_ms": round(record.execution_time_ms, 2),
    }
