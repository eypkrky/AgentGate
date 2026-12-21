import pytest
from app.services.risk_service import calculate_risk_score

def test_low_risk():
    features = {
        "total_actions": 10,
        "deny_rate": 0.1,
        "unique_resources": 2
    }

    result = calculate_risk_score(features)

    assert result["risk_score"] == 0
    assert result["risk_level"] == "LOW"
    assert result["intervention"] == "ALLOW"

def test_medium_risk():
    features = {
        "total_actions": 10,
        "deny_rate": 0.5,
        "unique_resources": 2
    }

    result = calculate_risk_score(features)

    assert result["risk_score"] == 30
    assert result["risk_level"] == "MEDIUM"
    assert result["intervention"] == "MONITOR"

def test_high_risk():
    features = {
        "total_actions": 100,
        "deny_rate": 0.8,
        "unique_resources": 10
    }

    result = calculate_risk_score(features)

    assert result["risk_score"] == 100
    assert result["risk_level"] == "HIGH"
    assert result["intervention"] == "APPROVAL"

def test_risk_score_does_not_exceed_100():
    features = {
        "total_actions": 1000,
        "deny_rate": 1.0,
        "unique_resources": 100
    }

    result = calculate_risk_score(features)

    assert result["risk_score"] == 100


from app.services.risk_service import make_final_decision

def test_policy_deny_always_blocks():
    risk_result = {
        "risk_score": 0,
        "risk_level": "LOW",
        "intervention": "ALLOW"
    }

    result = make_final_decision("DENY", risk_result)

    assert result["final_decision"] == "BLOCK"

def test_policy_allow_with_low_risk():
    risk_result = {
        "risk_score": 10,
        "risk_level": "LOW",
        "intervention": "ALLOW"
    }

    result = make_final_decision("ALLOW", risk_result)

    assert result["final_decision"] == "ALLOW"

def test_policy_allow_with_medium_risk():
    risk_result = {
        "risk_score": 40,
        "risk_level": "MEDIUM",
        "intervention": "MONITOR"
    }

    result = make_final_decision("ALLOW", risk_result)

    assert result["final_decision"] == "MONITOR"

def test_policy_allow_with_high_risk():
    risk_result = {
        "risk_score": 100,
        "risk_level": "HIGH",
        "intervention": "APPROVAL"
    }

    result = make_final_decision("ALLOW", risk_result)

    assert result["final_decision"] == "APPROVAL"

def test_invalid_policy_decision():
    risk_result = {
        "risk_score": 10,
        "risk_level": "LOW",
        "intervention": "ALLOW"
    }

    with pytest.raises(ValueError):
        make_final_decision("UNKNOWN", risk_result)

def test_high_error_rate_increases_risk_score():
    features = {
        "total_actions": 10,
        "deny_rate": 0.0,
        "unique_resources": 2,
        "error_rate": 0.5
    }

    result = calculate_risk_score(features)

    assert result["risk_score"] == 20
    assert result["risk_level"] == "LOW"
    assert result["intervention"] == "ALLOW"

def test_medium_error_rate_increases_risk_score():
    features = {
        "total_actions": 10,
        "deny_rate": 0.0,
        "unique_resources": 2,
        "error_rate": 0.3
    }

    result = calculate_risk_score(features)

    assert result["risk_score"] == 10

def test_low_error_rate_increases_risk_score():
    features = {
        "total_actions": 10,
        "deny_rate": 0.0,
        "unique_resources": 2,
        "error_rate": 0.1
    }

    result = calculate_risk_score(features)

    assert result["risk_score"] == 5

def test_error_rate_combines_with_other_risk_factors():
    features = {
        "total_actions": 50,
        "deny_rate": 0.4,
        "unique_resources": 5,
        "error_rate": 0.5
    }

    result = calculate_risk_score(features)

    assert result["risk_score"] == 75
    assert result["risk_level"] == "HIGH"
    assert result["intervention"] == "APPROVAL"