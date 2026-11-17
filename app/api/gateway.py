from fastapi import APIRouter, Depends, HTTPException
from app.core.dependencies import get_current_agent
from app.core.policy_engine import evaluate_policy
from app.database.models import Agent
from app.schemas.gateway import GatewayRequest

router = APIRouter(
    prefix = "/gateway",
    tags = ["Gateway"]
)

@router.post("/request")
def handle_gateway_request(
    request: GatewayRequest,
    current_agent: Agent = Depends(get_current_agent)
):
    policy_result = evaluate_policy(
        role = current_agent.role,
        action = request.action,
        resource = request.resource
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