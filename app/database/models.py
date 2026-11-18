from sqlalchemy import Column, Integer, String, Boolean, DateTime, Float, JSON
from sqlalchemy.sql import func
from app.database.database import Base

class Agent(Base):
    __tablename__ = "agents"

    id = Column(Integer, primary_key = True, index = True)
    name = Column(String, nullable = False)
    api_key_hash = Column("api_key", String, unique = True, nullable = False, index = True)
    role = Column(String, nullable = False, default = "viewer", server_default = "viewer")
    is_active = Column(Boolean, default = True)
    created_at = Column(
        DateTime(timezone = True),
        server_default = func.now()
    )

class Telemetry(Base):
    __tablename__ = "telemetry"

    id = Column(Integer, primary_key = True, index = True)
    agent_id = Column(Integer, nullable = False, index = True)
    session_id = Column(String, nullable = True, index = True)
    action = Column(String, nullable = False)
    resource = Column(String, nullable = False)
    decision = Column(String, nullable = False)
    reason = Column(String, nullable = True)
    timestamp = Column(
        DateTime(timezone = True),
        server_default = func.now(),
        nullable = False,
        index = True
    )

    latency_ms = Column(Float, nullable = True)
    context = Column(JSON, nullable = True)