"""The server owns mandatory controls. A scorer may only escalate them."""

from dataclasses import dataclass

from app.services.risk_adapter import RiskResult

ORDER = ("ALLOW", "MONITOR", "APPROVAL", "BLOCK")


@dataclass(frozen=True)
class Control:
    action: str
    code: str
    explanation: str
    score: float = 0
    level: str = "LOW"


def required_control(resource: str, count: int) -> Control:
    if resource in ("orders", "customers"):
        if count >= 500:
            return Control(
                "BLOCK",
                "VOLUME_BLOCK",
                "500 ve üzeri kayıt engellenir.",
                95,
                "CRITICAL",
            )
        if count >= 100:
            return Control(
                "APPROVAL",
                "VOLUME_REVIEW",
                "100 ve üzeri kayıt için onay gerekir.",
                75,
                "HIGH",
            )
        if count >= 20 or resource == "customers":
            return Control(
                "MONITOR",
                "SENSITIVE_READ",
                "Hacim veya müşteri verisi nedeniyle izleniyor.",
                35,
                "MEDIUM",
            )
    return Control("ALLOW", "PERMITTED", "Yetki ve kapsam kontrolleri geçti.")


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
