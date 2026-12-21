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

    execution_status = Column(
        String,
        nullable=False,
        default="NOT_EXECUTED",
        server_default="NOT_EXECUTED"
    )
    error_type = Column(String, nullable=True)
    execution_time_ms = Column(Float, nullable=True)
    final_decision = Column(String, nullable=True)
    risk = Column(JSON, nullable=True)
    review = Column(String, nullable=True)


class PolicyRule(Base):
    __tablename__ = "policy_rules"

    id = Column(Integer, primary_key=True)
    role = Column(String, nullable=False)
    action = Column(String, nullable=False)
    resource = Column(String, nullable=False)
    effect = Column(String, nullable=False)
    min_count = Column(Integer, nullable=False, default=1)
    enabled = Column(Boolean, nullable=False, default=True)
