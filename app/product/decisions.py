"""The server owns mandatory controls. A scorer or rule may only escalate them."""

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ORDER = ("ALLOW", "MONITOR", "APPROVAL", "BLOCK")


@dataclass(frozen=True)
class Control:
    action: str
    code: str
    explanation: str
    score: float = 0
    level: str = "LOW"


class RiskResult(BaseModel):
    model_config = ConfigDict(strict=True)
    risk_score: float = Field(ge=0, le=100)
    risk_level: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
    intervention: Literal["ALLOW", "MONITOR", "APPROVAL", "BLOCK"]


def escalate(*controls: Control) -> Control:
    return max(controls, key=lambda c: ORDER.index(c.action))


def decide(allowed, floor, evaluate):
    """Skip scoring entirely on a policy denial. Never trust a module's action alone."""
    if not allowed:
        return {
            "intervention": "BLOCK",
            "risk_score": None,
            "risk_level": "NOT_EVALUATED",
            "reason_code": "POLICY_DENIED",
            "explanation": "İzin bulunamadı veya engel kuralı eşleşti.",
        }
    try:
        risk = RiskResult.model_validate(evaluate())
    except Exception:
        return {
            "intervention": "BLOCK",
            "risk_score": None,
            "risk_level": "UNAVAILABLE",
            "reason_code": "SCORER_UNAVAILABLE",
            "explanation": "Risk değerlendirmesi tamamlanamadı.",
        }

    rank = max(
        ORDER.index(risk.intervention),
        2 if risk.risk_score >= 70 else 1 if risk.risk_score >= 30 else 0,
        {"LOW": 0, "MEDIUM": 1, "HIGH": 2, "CRITICAL": 3}[risk.risk_level],
    )
    mandatory = ORDER.index(floor.action) >= rank
    action = floor.action if mandatory else ORDER[rank]
    return {
        "intervention": action,
        "risk_score": max(risk.risk_score, floor.score),
        "risk_level": ("LOW", "MEDIUM", "HIGH", "CRITICAL")[ORDER.index(action)],
        "reason_code": floor.code if mandatory else "BEHAVIOR_" + action,
        "explanation": floor.explanation
        if mandatory
        else "Davranış analizi ek kontrol gerektiriyor.",
    }
