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


# Existing integrations may still refer to this name.
demo_score = history_score


MODULE = os.getenv("AGENTGATE_RISK_MODULE")
scorer = import_module(MODULE).calculate_risk_score if MODULE else history_score


def calculate_risk_score(features: dict) -> dict:
    return RiskResult.model_validate(scorer(features)).model_dump()
