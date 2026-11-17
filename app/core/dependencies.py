from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session
from app.core.config import settings
from app.database.database import get_db
from app.services.agent_service import authenticate_agent

def get_current_agent(
        api_key: str = Header(default = None, alias = settings.API_KEY_NAME),
        db: Session = Depends(get_db)
):
    if not api_key:
        raise HTTPException(
            status_code = status.HTTP_401_UNAUTHORIZED,
            detail = "API key is missing"
        )

    agent = authenticate_agent(
        db = db,
        api_key = api_key
    )

    if not agent:
        raise HTTPException(
            status_code = status.HTTP_401_UNAUTHORIZED,
            detail = "Invalid or inactive API key"
        )

    return agent