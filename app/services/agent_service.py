from sqlalchemy.orm import Session
from app.database.models import Agent
from app.core.security import generate_api_key, hash_api_key

def create_agent(db: Session, name: str):
    api_key = generate_api_key()
    api_key_hash = hash_api_key(api_key)

    agent = Agent(
        name = name,
        api_key_hash = api_key_hash
    )

    db.add(agent)
    db.commit()
    db.refresh(agent)

    return{
        "agent": agent,
        "api_key": api_key
    }

def authenticate_agent(db: Session, api_key: str):
    api_key_hash = hash_api_key(api_key)

    agent = db.query(Agent).filter(
        Agent.api_key_hash == api_key_hash
    ).first()

    if not agent:
        return None

    if not agent.is_active:
        return None

    return agent