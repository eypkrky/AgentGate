
import logging
import time

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_agent
from app.core.policy_engine import check_request
from app.database.database import get_db
from app.database.models import Agent
from app.schemas.gateway import GatewayRequest
from app.services.telemetry_service import create_telemetry
from app.services.behavior_feature_service import analyze_agent_behavior
from app.services.risk_adapter import calculate_risk_score
from app.services.risk_service import make_final_decision
from app.services.tool_service import execute_tool


router = APIRouter(
    prefix="/gateway",
    tags=["Gateway"]
)


@router.post("/request")
def handle_gateway_request(
    request: GatewayRequest,
    current_agent: Agent = Depends(get_current_agent),
    db: Session = Depends(get_db)
):
    start_time = time.perf_counter()

    # 1. Policy Engine: Önce yetkilendirme yap.
    resource = request.resource.strip().lower()
    count = request.context.get("count", 1)
    if resource in ("orders", "customers") and (type(count) is not int or not 1 <= count <= 1000):
        raise HTTPException(422, "Kayıt sayısı 1 ile 1000 arasında olmalı.")
    policy_result = check_request(db, current_agent, request)

    # 2. Policy DENY ise risk analizinden bağımsız olarak BLOCK.
    if policy_result["decision"] == "DENY":
        final_result = make_final_decision(
            policy_decision="DENY",
            risk_result={}
        )

        risk_result = {
            "risk_score": None,
            "risk_level": "NOT_EVALUATED",
            "intervention": "BLOCK"
        }

    else:
        # 3. Agent'ın geçmiş telemetri kayıtlarını analiz et.
        features = analyze_agent_behavior(
            db=db,
            agent_id=current_agent.id
        )

        # 4. Davranış özelliklerinden risk puanı hesapla.
        if resource in ("orders", "customers"):
            features["request"] = {
                "agent_id": current_agent.id, "role": current_agent.role,
                "session_id": request.session_id, "action": request.action.strip().lower(),
                "resource": resource, "count": count
            }
        try:
            risk_result = calculate_risk_score(features)
        except Exception:
            logging.exception("Risk analizi başarısız oldu")
            risk_result = {
                "risk_score": None, "risk_level": "UNAVAILABLE", "intervention": "BLOCK"
            }

        # 5. Nihai müdahale kararını oluştur.
        final_result = make_final_decision(
            policy_decision=policy_result["decision"],
            risk_result=risk_result
        )

    latency_ms = (time.perf_counter() - start_time) * 1000

    final_decision = final_result["final_decision"]

    # 6. BLOCK veya APPROVAL durumunda araç çalıştırma.
    if final_decision in ["BLOCK", "APPROVAL"]:

        try:
            record = create_telemetry(
                db=db,
                agent_id=current_agent.id,
                session_id=request.session_id,
                action=request.action,
                resource=request.resource,
                decision=policy_result["decision"],
                final_decision=final_decision,
                risk=risk_result,
                reason=final_result["reason"],
                latency_ms=latency_ms,
                context=request.context,
                execution_status="NOT_EXECUTED"
            )
        except Exception:
            db.rollback()
            raise HTTPException(
                status_code=500,
                detail="Telemetry record could not be saved."
            )

        status_code = 403 if final_decision == "BLOCK" else 202

        raise HTTPException(
            status_code=status_code,
            detail={
                "event_id": record.id,
                "policy_reason": policy_result["reason"],
                "decision": policy_result["decision"],
                "policy_decision": policy_result["decision"],
                "final_decision": final_decision,
                "risk": risk_result,
                "reason": final_result["reason"]
            }
        )

    # 7. İzin verilen aracı çalıştır.
    execution_start = time.perf_counter()

    try:
        tool_result = execute_tool(
            action=request.action.strip().lower(),
            resource=request.resource.strip().lower(),
            context=request.context
        )

        execution_status = tool_result["status"]
        error_type = None

    except ValueError as error:
        tool_result = {
            "status": "FAILED",
            "error": str(error)
        }
        execution_status = "FAILED"
        error_type = type(error).__name__

    except Exception:
        tool_result = {
            "status": "FAILED",
            "error": "Tool execution failed."
        }
        execution_status = "FAILED"
        error_type = "ToolExecutionError"

    execution_time_ms = (
        time.perf_counter() - execution_start
    ) * 1000

    # 8. Gerçek işlem sonucunu telemetriye kaydet.
    try:
        record = create_telemetry(
            db=db,
            agent_id=current_agent.id,
            session_id=request.session_id,
            action=request.action,
            resource=request.resource,
            decision=policy_result["decision"],
            final_decision=final_decision,
            risk=risk_result,
            reason=final_result["reason"],
            latency_ms=latency_ms,
            context=request.context,
            execution_status=execution_status,
            error_type=error_type,
            execution_time_ms=execution_time_ms
        )

    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Telemetry record could not be saved."
        )

    # 9. İşlem sonucunu döndür.
    return {
        "event_id": record.id,
        "policy_reason": policy_result["reason"],
        "message": "Gateway request processed successfully",
        "decision": policy_result["decision"],
        "policy_decision": policy_result["decision"],
        "final_decision": final_decision,
        "risk": risk_result,
        "execution": tool_result,
        "execution_status": execution_status,
        "execution_time_ms": round(execution_time_ms, 2),
        "agent_id": current_agent.id,
        "agent_name": current_agent.name,
        "agent_role": current_agent.role,
        "action": request.action,
        "resource": request.resource,
        "context": request.context,
        "session_id": request.session_id
    }
