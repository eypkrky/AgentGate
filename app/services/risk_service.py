
def calculate_risk_score(features: dict) -> dict:
    """
    Davranış özelliklerine göre risk puanı hesaplar.
    Risk puanı 0 ile 100 arasındadır.
    """

    risk_score = 0

    total_actions = features.get("total_actions", 0)
    deny_rate = features.get("deny_rate", 0)
    unique_resources = features.get("unique_resources", 0)
    error_rate = features.get("error_rate", 0)

    # Çok fazla reddedilen işlem varsa risk artır.
    if deny_rate >= 0.7:
        risk_score += 50
    elif deny_rate >= 0.4:
        risk_score += 30
    elif deny_rate >= 0.2:
        risk_score += 15

    # Çok fazla farklı kaynağa erişim varsa risk artır.
    if unique_resources >= 10:
        risk_score += 30
    elif unique_resources >= 5:
        risk_score += 15

    # Çok fazla işlem gerçekleştirilmişse risk artır.
    if total_actions >= 100:
        risk_score += 20
    elif total_actions >= 50:
        risk_score += 10

    # İşlem hata oranı yüksekse risk artır.
    if error_rate >= 0.5:
        risk_score += 20
    elif error_rate >= 0.3:
        risk_score += 10
    elif error_rate >= 0.1:
        risk_score += 5

    # Risk puanı 100 ile sınırlandırılır.
    risk_score = min(risk_score, 100)

    if risk_score >= 70:
        risk_level = "HIGH"
        intervention = "APPROVAL"
    elif risk_score >= 30:
        risk_level = "MEDIUM"
        intervention = "MONITOR"
    else:
        risk_level = "LOW"
        intervention = "ALLOW"

    return {
        "risk_score": risk_score,
        "risk_level": risk_level,
        "intervention": intervention
    }


def make_final_decision(policy_decision: str, risk_result: dict) -> dict:
    """
    Policy Engine ve Risk Engine sonuçlarını birleştirir.

    Policy DENY kararı her zaman önceliklidir.
    """

    policy_decision = policy_decision.strip().upper()

    if policy_decision == "DENY":
        return {
            "final_decision": "BLOCK",
            "reason": "Policy Engine denied this action."
        }

    if policy_decision != "ALLOW":
        raise ValueError("Invalid policy decision.")

    intervention = risk_result["intervention"]

    if intervention not in ["ALLOW", "MONITOR", "APPROVAL", "BLOCK"]:
        raise ValueError("Invalid risk intervention.")

    return {
        "final_decision": intervention,
        "reason": f"Policy allowed the action. Risk level: {risk_result['risk_level']}."
    }
