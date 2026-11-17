from fastapi import APIRouter, Depends
from app.core.dependencies import get_current_agent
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
    return{
        "message": "Gateway request received successfully",
        "agent_id": current_agent.id,
        "agent_name": current_agent.name,
        "action": request.action,
        "resource": request.resource,
        "context": request.context,
        "session_id": request.session_id
    }