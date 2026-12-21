"""Yerel demo paneli. Yalnızca demo başlatıcısı bu yolları etkinleştirir."""
import secrets
import time
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.api.gateway import handle_gateway_request
from app.core.policy_engine import check_request
from app.database.database import get_db
from app.database.models import Agent, PolicyRule, Telemetry
from app.schemas.gateway import GatewayRequest
from app.services.agent_service import authenticate_agent, create_agent
from app.services.local_agent import model_name, plan_task, TOOLS
from app.services.risk_adapter import MODULE
from app.services.tool_service import execute_tool

panel_key = secrets.token_urlsafe(32)
agent_keys = {}


def require_admin(x_panel_key: str = Header(default="")):
    if not secrets.compare_digest(x_panel_key, panel_key):
        raise HTTPException(401, "Başlatıcının açtığı panel bağlantısını kullanın.")


router = APIRouter(prefix="/panel", dependencies=[Depends(require_admin)])
Role = Literal["support", "finance", "admin", "viewer", "analyst"]


class AgentSettings(BaseModel):
    role: Role
    is_active: bool


class Rule(BaseModel):
    role: Role
    action: Literal["read", "export"]
    resource: Literal["orders", "customers"]
    min_count: int = Field(ge=1, le=1000)
    effect: Literal["ALLOW", "DENY"]


class Task(BaseModel):
    agent_id: int
    task: str = Field(min_length=1, max_length=400)


def prepare_demo(db):
    for name, role in [("Destek", "support"), ("Finans", "finance"), ("Yönetici", "admin")]:
        created = create_agent(db, name)
        agent = created["agent"]
        agent_keys[agent.id] = created["api_key"]
        agent.role = role
    for role in ("support", "finance"):
        for resource in ("orders", "customers"):
            db.add(PolicyRule(role=role, resource=resource, action="read", effect="ALLOW"))
            if role == "finance":
                db.add(PolicyRule(role=role, resource=resource, action="export", effect="ALLOW"))
    db.add(PolicyRule(role="support", resource="customers", action="read", min_count=50, effect="DENY"))
    db.commit()


@router.get("/model")
def model_status():
    try:
        return {"model": model_name()}
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        raise HTTPException(503, "Yerel model hazır değil. llama-server bağlantısını kontrol edin.")


@router.get("/state")
def state(db: Session = Depends(get_db)):
    agents = db.query(Agent).order_by(Agent.id).all()
    records = db.query(Telemetry).order_by(Telemetry.id.desc()).all()
    return {
        "agents": [
            {"id": a.id, "name": a.name, "role": a.role, "is_active": a.is_active,
             "local": a.id in agent_keys}
            for a in agents
        ],
        "rules": db.query(PolicyRule).order_by(PolicyRule.id).all(),
        "events": records,
        "risk_module": MODULE or "demo"
    }


@router.patch("/agents/{agent_id}")
def edit_agent(agent_id: int, settings: AgentSettings, db: Session = Depends(get_db)):
    agent = db.get(Agent, agent_id)
    if not agent:
        raise HTTPException(404, "Ajan bulunamadı.")
    agent.role = settings.role
    agent.is_active = settings.is_active
    db.commit()
    return {"id": agent_id}


@router.post("/rules")
def add_rule(rule: Rule, db: Session = Depends(get_db)):
    item = PolicyRule(**rule.model_dump())
    db.add(item)
    db.commit()
    return {"id": item.id}


@router.put("/rules/{rule_id}")
def set_rule(rule_id: int, enabled: bool, db: Session = Depends(get_db)):
    item = db.get(PolicyRule, rule_id)
    if not item:
        raise HTTPException(404, "Kural bulunamadı.")
    item.enabled = enabled
    db.commit()
    return {"id": rule_id}


@router.post("/run")
def run_task(data: Task, db: Session = Depends(get_db)):
    key = agent_keys.get(data.agent_id)
    if not key or not data.task.strip():
        raise HTTPException(422, "Bir demo ajanı ve görev seçin.")
    try:
        model, call = plan_task(data.task)
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        raise HTTPException(503, "Modelden geçerli bir araç çağrısı alınamadı. İşlem yapılmadı.")
    if call.tool == "unsupported":
        raise HTTPException(422, "Model bu görevi desteklemiyor. Müşteri veya sipariş için tek işlem isteyin.")

    # Model, rol veya anahtar belirleyemez. Kimliği işlem anında doğrula.
    agent = authenticate_agent(db, key)
    if not agent:
        raise HTTPException(403, "Bu ajan pasif.")
    action, resource = TOOLS[call.tool]
    request = GatewayRequest(
        action=action, resource=resource, session_id=f"demo-{agent.id}",
        context={"count": call.count, "task": data.task, "model": model, "role": agent.role}
    )
    try:
        result = handle_gateway_request(request, agent, db)
    except HTTPException as error:
        if error.status_code not in (403, 202):
            raise
        result = error.detail
    return result


@router.post("/reviews/{event_id}")
def review(event_id: int, approve: bool, db: Session = Depends(get_db)):
    # Tek bir istek bekleyen kaydı alabilir. Hata olursa işlem geri alınır.
    claim = db.execute(
        update(Telemetry)
        .where(Telemetry.id == event_id, Telemetry.review == "PENDING")
        .values(review="APPROVED" if approve else "REJECTED")
    )
    if claim.rowcount != 1:
        raise HTTPException(409, "Bu istek artık onay beklemiyor.")

    event = db.get(Telemetry, event_id)
    result = None
    if approve:
        agent = db.get(Agent, event.agent_id)
        if not agent or not agent.is_active or check_request(db, agent, event)["decision"] != "ALLOW":
            raise HTTPException(409, "Ajanın güncel yetkileri bu işleme izin vermiyor.")
        start = time.perf_counter()
        try:
            result = execute_tool(event.action.strip().lower(), event.resource.strip().lower(), event.context)
            event.execution_status = result["status"]
        except ValueError as error:
            event.execution_status = "FAILED"
            event.error_type = type(error).__name__
            result = {"status": "FAILED", "error": str(error)}
        event.execution_time_ms = (time.perf_counter() - start) * 1000
    db.commit()
    return {"event_id": event_id, "execution": result}
