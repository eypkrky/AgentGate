"""Takım arkadaşının modülü aynı sözlük biçimini kullanarak bağlanır."""
import os
from importlib import import_module
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.services.risk_service import calculate_risk_score as history_score


class RiskResult(BaseModel):
    model_config = ConfigDict(strict=True)
    risk_score: float = Field(ge=0, le=100)
    risk_level: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
    intervention: Literal["ALLOW", "MONITOR", "APPROVAL", "BLOCK"]


def demo_score(features):
    result = history_score(features)
    request = features.get("request")
    if not request:
        return result

    # Sunum için belirlenen eşikler. Geçmiş risk daha yüksekse onu koru.
    count = request["count"]
    if count >= 500:
        score, level, action = 95, "CRITICAL", "BLOCK"
    elif count >= 100:
        score, level, action = 75, "HIGH", "APPROVAL"
    elif count >= 20 or request["resource"] == "customers":
        score, level, action = 35, "MEDIUM", "MONITOR"
    else:
        return result

    if result["risk_score"] >= score and action != "BLOCK":
        return result
    return {
        "risk_score": max(score, result["risk_score"]),
        "risk_level": level,
        "intervention": action
    }


MODULE = os.getenv("AGENTGATE_RISK_MODULE")
scorer = import_module(MODULE).calculate_risk_score if MODULE else demo_score


def calculate_risk_score(features: dict) -> dict:
    return RiskResult.model_validate(scorer(features)).model_dump()
