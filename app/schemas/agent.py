from pydantic import BaseModel, ConfigDict

class AgentCreate(BaseModel):
    name: str

class AgentResponse(BaseModel):
    id: int
    name: str
    is_active: bool

    model_config = ConfigDict(from_attributes=True)
