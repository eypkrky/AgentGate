"""Per-agent rolling 24-hour token and USD budget limits."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field
from sqlalchemy import func

from .auth import Body, admin, human, session
from .decisions import Control
from .store import AgentBudget, BudgetUsage, Worker, audit, lock, now

router = APIRouter(prefix="/v1")
WINDOW = 86400


def _supervisor(actor=Depends(human)):
    if actor.role not in ("admin", "auditor", "reviewer"):
        raise HTTPException(403, "Denetim yetkisi gerekli.")
    return actor


def usage_totals(db, agent_id: str, t: int | None = None) -> tuple[int, float]:
    instant = now() if t is None else t
    tokens, cost = (
        db.query(
            func.coalesce(func.sum(BudgetUsage.tokens), 0),
            func.coalesce(func.sum(BudgetUsage.cost_usd), 0.0),
        )
        .filter(BudgetUsage.agent == agent_id, BudgetUsage.created >= instant - WINDOW)
        .one()
    )
    return int(tokens or 0), float(cost or 0.0)


def check_budget(
    db,
    agent_id: str,
    *,
    tokens: int = 0,
    cost_usd: float = 0.0,
    payload_bytes: int = 0,
) -> tuple[Control | None, int, float]:
    budget = db.get(AgentBudget, agent_id)
    if budget is None:
        return None, int(tokens), float(cost_usd)
    eff_tokens = (
        int(tokens)
        if tokens > 0
        else (max(1, payload_bytes // 4) if budget.max_tokens_day is not None else 0)
    )
    eff_usd = float(cost_usd)
    used_tokens, used_usd = usage_totals(db, agent_id)
    next_tokens = used_tokens + eff_tokens
    next_usd = used_usd + eff_usd

    if (budget.max_tokens_day is not None and next_tokens > budget.max_tokens_day) or (
        budget.max_usd_day is not None and next_usd > budget.max_usd_day
    ):
        return (
            Control(
                "BLOCK",
                "BUDGET_LIMIT",
                "Ajanın 24 saatlik token veya maliyet bütçesi doldu.",
                95,
                "CRITICAL",
            ),
            eff_tokens,
            eff_usd,
        )

    ratio = budget.warn_pct / 100.0
    if (
        budget.max_tokens_day is not None
        and next_tokens >= budget.max_tokens_day * ratio
    ) or (budget.max_usd_day is not None and next_usd >= budget.max_usd_day * ratio):
        return (
            Control(
                "MONITOR",
                "BUDGET_WARNING",
                "Ajan günlük bütçe eşiğine yaklaştı.",
                40,
                "MEDIUM",
            ),
            eff_tokens,
            eff_usd,
        )

    return None, eff_tokens, eff_usd


def record_usage(db, agent_id: str, job_id: str, tokens: int, cost_usd: float) -> None:
    if tokens > 0 or cost_usd > 0.0:
        db.add(
            BudgetUsage(
                agent=agent_id,
                job_id=job_id,
                tokens=int(tokens),
                cost_usd=round(float(cost_usd), 6),
                created=now(),
            )
        )


def _view(db, worker: Worker) -> dict:
    budget = db.get(AgentBudget, worker.id)
    used_tokens, used_usd = usage_totals(db, worker.id)
    return {
        "agent": worker.id,
        "name": worker.name,
        "max_tokens_day": budget.max_tokens_day if budget else None,
        "max_usd_day": budget.max_usd_day if budget else None,
        "warn_pct": budget.warn_pct if budget else 80,
        "used_tokens_24h": used_tokens,
        "used_usd_24h": round(used_usd, 6),
    }


@router.get("/budgets")
def list_budgets(actor=Depends(_supervisor), db=Depends(session)):
    workers = db.query(Worker).order_by(Worker.name).all()
    return {"items": [_view(db, w) for w in workers]}


class BudgetInput(Body):
    max_tokens_day: int | None = Field(default=None, ge=1, le=1_000_000_000)
    max_usd_day: float | None = Field(default=None, ge=0.001, le=1_000_000.0)
    warn_pct: int = Field(default=80, ge=50, le=99)


@router.post("/agents/{agent_id}/budget")
def set_budget(
    agent_id: str, data: BudgetInput, actor=Depends(admin), db=Depends(session)
):
    lock(db)
    worker = db.get(Worker, agent_id)
    if not worker:
        raise HTTPException(404, "Ajan bulunamadı.")
    budget = db.get(AgentBudget, agent_id)
    if budget is None:
        budget = AgentBudget(
            agent=agent_id,
            max_tokens_day=data.max_tokens_day,
            max_usd_day=data.max_usd_day,
            warn_pct=data.warn_pct,
            updated=now(),
        )
        db.add(budget)
    else:
        budget.max_tokens_day = data.max_tokens_day
        budget.max_usd_day = data.max_usd_day
        budget.warn_pct = data.warn_pct
        budget.updated = now()
    audit(
        db,
        actor.user,
        "BUDGET_UPDATED",
        agent_id,
        max_tokens_day=data.max_tokens_day,
        max_usd_day=data.max_usd_day,
        warn_pct=data.warn_pct,
    )
    db.commit()
    return _view(db, worker)
