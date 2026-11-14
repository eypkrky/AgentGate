from fastapi import FastAPI

app = FastAPI(
    title = "AgentGate",
    description = "AI Agent Security Gateway API",
    version = "0.1.0"
)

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

