import os
import secrets
from fastapi import Header, HTTPException
from fastapi import APIRouter
from sqlalchemy.orm import Session
from app.database.database import get_db
from app.schemas.agent import AgentCreate
from app.services.agent_service import create_agent
from app.core.dependencies import get_current_agent
from app.database.models import Agent
from fastapi import Depends

router = APIRouter(
    prefix = "/agents",
    tags = ["Agents"]
)

@router.post("/register")
def register_agent(
    agent_data: AgentCreate,
    x_admin_key: str = Header(default=""),
    db: Session = Depends(get_db)
):
    admin = os.getenv("AGENTGATE_REGISTRATION_KEY")
    if not admin or not secrets.compare_digest(admin.encode(), x_admin_key.encode()):
        raise HTTPException(403, "Ajan kaydı için yönetici yetkisi gerekli.")
    result = create_agent(
        db = db,
        name = agent_data.name
    )

    return{
        "message": "Agent registered successfully",
        "agent_id": result["agent"].id,
        "name": result["agent"].name,
        "api_key": result["api_key"]
    }

@router.get("/me")
def get_agent_info(
    current_agent: Agent = Depends(get_current_agent)
):
    return{
        "message": "Agent authentication successful",
        "agent_id": current_agent.id,
        "name": current_agent.name,
        "is_active": current_agent.is_active
    }
