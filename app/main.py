from contextlib import asynccontextmanager

from fastapi import FastAPI
from app.database.database import engine, get_db
from app.database.setup import prepare_database
from app.api.agents import router as agents_router
from app.api.gateway import router as gateway_router
from app.api.telemetry import router as telemetry_router

@asynccontextmanager
async def lifespan(app):
    if get_db not in app.dependency_overrides:
        prepare_database(engine)
    yield


app = FastAPI(
    lifespan=lifespan,
    title = "AgentGate",
    description = "AI Agent Security Gateway API",
    version = "0.1.0"
)

app.include_router(agents_router)
app.include_router(gateway_router)
app.include_router(telemetry_router)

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
