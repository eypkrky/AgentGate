"""Per-agent rolling 24-hour token and exact micro-USD budget limits."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field
from sqlalchemy import case, func

from .auth import Body, admin, human, session
from .decisions import Control
from .store import AgentBudget, BudgetUsage, Worker, audit, lock, now

router = APIRouter(prefix="/v1")
WINDOW = 86400
MICRO = Decimal("1000000")


def usd_to_micro(value: float | int | Decimal | None) -> int | None:
    if value is None:
        return None
    return int(
        (Decimal(str(value)) * MICRO).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    )


def micro_to_usd(micro: int | None) -> float | None:
    if micro is None:
        return None
    return float(Decimal(micro) / MICRO)


def _supervisor(actor=Depends(human)):
    if actor.role not in ("admin", "auditor", "reviewer"):
        raise HTTPException(403, "Denetim yetkisi gerekli.")
    return actor


def _budget_cap_micro(budget: AgentBudget) -> int | None:
    if budget.max_micro_usd_day is not None:
        return int(budget.max_micro_usd_day)
    if budget.max_usd_day is not None:
        return usd_to_micro(budget.max_usd_day)
    return None


def usage_totals(db, agent_id: str, t: int | None = None) -> tuple[int, int, int]:
    instant = now() if t is None else t
    tokens, micro_usd, unknown_calls = (
        db.query(
            func.coalesce(func.sum(BudgetUsage.tokens), 0),
            func.coalesce(func.sum(BudgetUsage.cost_micro_usd), 0),
            func.coalesce(
                func.sum(case((BudgetUsage.cost_source == "unknown", 1), else_=0)), 0
            ),
        )
        .filter(BudgetUsage.agent == agent_id, BudgetUsage.created >= instant - WINDOW)
        .one()
    )
    return int(tokens or 0), int(micro_usd or 0), int(unknown_calls or 0)


def _exceeds_limit(budget: AgentBudget, tokens: int, micro_usd: int) -> bool:
    cap_micro = _budget_cap_micro(budget)
    return (budget.max_tokens_day is not None and tokens > budget.max_tokens_day) or (
        cap_micro is not None and micro_usd > cap_micro
    )


def budget_exceeded(db, agent_id: str) -> bool:
    """Recheck a previously admitted job without charging its usage a second time."""
    budget = db.get(AgentBudget, agent_id, populate_existing=True)
    if budget is None:
        return False
    tokens, micro_usd, _ = usage_totals(db, agent_id)
    return _exceeds_limit(budget, tokens, micro_usd)


def check_budget(
    db,
    agent_id: str,
    *,
    usage=None,
    verified_usage: dict | None = None,
    payload_bytes: int = 0,
) -> tuple[Control | None, int, int, str, str]:
    """Evaluate token and cost dimensions independently.

    Only server-provided `verified_usage` can mark entries as `verified`;
    caller-supplied fields are always classified as `reported`.
    """
    budget = db.get(AgentBudget, agent_id)
    cap_micro = _budget_cap_micro(budget) if budget is not None else None
    has_token_cap = budget is not None and budget.max_tokens_day is not None

    if verified_usage and verified_usage.get("tokens") is not None:
        eff_tokens = int(verified_usage["tokens"])
        token_source = "verified"
    elif usage is not None and getattr(usage, "tokens", None) is not None:
        eff_tokens = int(usage.tokens)
        token_source = "reported"
    elif has_token_cap:
        eff_tokens = max(1, payload_bytes // 4)
        token_source = "estimated"
    else:
        eff_tokens = 0
        token_source = "none"

    if verified_usage and verified_usage.get("cost_usd") is not None:
        eff_micro = usd_to_micro(verified_usage["cost_usd"]) or 0
        cost_source = "verified"
    elif usage is not None and getattr(usage, "cost_usd", None) is not None:
        eff_micro = usd_to_micro(usage.cost_usd) or 0
        cost_source = "reported"
    elif cap_micro is not None:
        eff_micro = 0
        cost_source = "unknown"
    else:
        eff_micro = 0
        cost_source = "none"

    if budget is None:
        return None, eff_tokens, eff_micro, token_source, cost_source

    used_tokens, used_micro, _ = usage_totals(db, agent_id)
    next_tokens = used_tokens + eff_tokens
    next_micro = used_micro + eff_micro

    if _exceeds_limit(budget, next_tokens, next_micro):
        return (
            Control(
                "BLOCK",
                "BUDGET_LIMIT",
                "Ajanın 24 saatlik token veya maliyet bütçesi doldu.",
                95,
                "CRITICAL",
            ),
            eff_tokens,
            eff_micro,
            token_source,
            cost_source,
        )

    if (has_token_cap and next_tokens * 100 >= budget.max_tokens_day * budget.warn_pct) or (
        cap_micro is not None and next_micro * 100 >= cap_micro * budget.warn_pct
    ):
        return (
            Control(
                "MONITOR",
                "BUDGET_WARNING",
                "Ajan günlük bütçe eşiğine yaklaştı.",
                40,
                "MEDIUM",
            ),
            eff_tokens,
            eff_micro,
            token_source,
            cost_source,
        )

    if cap_micro is not None and cost_source == "unknown":
        return (
            Control(
                "MONITOR",
                "BUDGET_COST_UNKNOWN",
                "USD bütçeli ajan için çağrı maliyeti bildirilmedi.",
                40,
                "MEDIUM",
            ),
            eff_tokens,
            eff_micro,
            token_source,
            cost_source,
        )

    return None, eff_tokens, eff_micro, token_source, cost_source


def record_usage(
    db,
    agent_id: str,
    job_id: str,
    tokens: int,
    cost_micro_usd: int,
    token_source: str,
    cost_source: str,
) -> None:
    if tokens > 0 or cost_micro_usd > 0 or cost_source == "unknown":
        summary_source = (
            cost_source if cost_source != "none" else token_source
        )
        db.add(
            BudgetUsage(
                agent=agent_id,
                job_id=job_id,
                tokens=int(tokens),
                cost_usd=micro_to_usd(cost_micro_usd) or 0.0,
                cost_micro_usd=int(cost_micro_usd),
                usage_source=summary_source,
                token_source=token_source,
                cost_source=cost_source,
                created=now(),
            )
        )


def _view(db, worker: Worker) -> dict:
    budget = db.get(AgentBudget, worker.id)
    used_tokens, used_micro, unknown_calls = usage_totals(db, worker.id)
    cap_micro = _budget_cap_micro(budget) if budget else None
    return {
        "agent": worker.id,
        "name": worker.name,
        "max_tokens_day": budget.max_tokens_day if budget else None,
        "max_usd_day": micro_to_usd(cap_micro),
        "max_micro_usd_day": cap_micro,
        "warn_pct": budget.warn_pct if budget else 80,
        "used_tokens_24h": used_tokens,
        "used_usd_24h": micro_to_usd(used_micro) or 0.0,
        "used_micro_usd_24h": used_micro,
        "unknown_cost_calls_24h": unknown_calls,
    }


@router.get("/budgets")
def list_budgets(actor=Depends(_supervisor), db=Depends(session)):
    workers = db.query(Worker).order_by(Worker.name).all()
    return {"items": [_view(db, w) for w in workers]}


class BudgetInput(Body):
    max_tokens_day: int | None = Field(default=None, ge=1, le=1_000_000_000)
    max_usd_day: float | None = Field(default=None, ge=0.000001, le=1_000_000.0)
    warn_pct: int = Field(default=80, ge=50, le=99)


@router.post("/agents/{agent_id}/budget")
def set_budget(
    agent_id: str, data: BudgetInput, actor=Depends(admin), db=Depends(session)
):
    lock(db)
    worker = db.get(Worker, agent_id)
    if not worker:
        raise HTTPException(404, "Ajan bulunamadı.")
    cap_micro = usd_to_micro(data.max_usd_day)
    cap_float = micro_to_usd(cap_micro)
    budget = db.get(AgentBudget, agent_id)
    if budget is None:
        budget = AgentBudget(
            agent=agent_id,
            max_tokens_day=data.max_tokens_day,
            max_usd_day=cap_float,
            max_micro_usd_day=cap_micro,
            warn_pct=data.warn_pct,
            updated=now(),
        )
        db.add(budget)
    else:
        budget.max_tokens_day = data.max_tokens_day
        budget.max_usd_day = cap_float
        budget.max_micro_usd_day = cap_micro
        budget.warn_pct = data.warn_pct
        budget.updated = now()
    audit(
        db,
        actor.user,
        "BUDGET_UPDATED",
        agent_id,
        max_tokens_day=data.max_tokens_day,
        max_micro_usd_day=cap_micro,
        warn_pct=data.warn_pct,
    )
    db.commit()
    return _view(db, worker)
