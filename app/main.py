from fastapi import FastAPI
from app.api.agents import router as agents_router
from app.api.gateway import router as gateway_router

app = FastAPI(
    title = "AgentGate",
    description = "AI Agent Security Gateway API",
    version = "0.1.0"
)

app.include_router(agents_router)
app.include_router(gateway_router)

@app.get("/")

def root():
    return{
        "project": "AgentGate",
        "message": "AgentGate backend is running!"
    }

@app.get("/health")

def health_check():
    return{
        "status": "healthy"
    }