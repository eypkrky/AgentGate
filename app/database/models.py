from sqlalchemy import Column, Integer, String, Boolean, DateTime
from sqlalchemy.sql import func
from app.database.database import Base

class Agent(Base):
    __tablename__ = "agents"

    id = Column(Integer, primary_key = True, index = True)
    name = Column(String, nullable = False)
    api_key_hash = Column("api_key", String, unique = True, nullable = False, index = True)
    is_active = Column(Boolean, default = True)
    created_at = Column(
        DateTime(timezone = True),
        server_default = func.now()
    )