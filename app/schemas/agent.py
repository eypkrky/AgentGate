from pydantic import BaseModel

class AgentCreate(BaseModel):
    name: str

class AgentResponse(BaseModel):
    id: int
    name: str
    is_active: bool

    class Config:
        from_attributes = True