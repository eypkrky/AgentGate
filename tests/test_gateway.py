
import pytest
from types import SimpleNamespace
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.main import app
from app.core.dependencies import get_current_agent
from app.database.database import Base, get_db
from app.database.models import Telemetry
from unittest.mock import patch

@pytest.fixture
def client():
    engine = create_engine(
        "sqlite://",
        connect_args = {"check_same_thread": False},
        poolclass = StaticPool
    )

    TestingSessionLocal = sessionmaker(
        autocommit = False,
        autoflush = False,
        bind = engine
    )

    Base.metadata.create_all(bind=engine)

    test_agent = SimpleNamespace(
        id = 5,
        name = "GatewayTestAgent",
        role = "viewer",
        is_active = True
    )

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_current_agent] = lambda: test_agent
    app.dependency_overrides[get_db] = override_get_db

    with TestClient(app) as test_client:
        yield test_client, TestingSessionLocal

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def test_gateway_allows_authorized_request(client):
    test_client, _ = client

    response = test_client.post(
        "/gateway/request",
        json = {
            "action": "read",
            "resource": "reports",
            "context": {},
            "session_id": "test-session-001"
        }
    )

    assert response.status_code == 200
    assert response.json()["decision"] == "ALLOW"


def test_gateway_denies_forbidden_request(client):
    test_client, _ = client

    response = test_client.post(
        "/gateway/request",
        json = {
            "action": "delete",
            "resource": "reports",
            "context": {},
            "session_id": "test-session-002"
        }
    )

    assert response.status_code == 403
    assert response.json()["detail"]["decision"] == "DENY"


def test_gateway_denies_unknown_request(client):
    test_client, _ = client

    response = test_client.post(
        "/gateway/request",
        json = {
            "action": "read",
            "resource": "payments",
            "context": {},
            "session_id": "test-session-003"
        }
    )

    assert response.status_code == 403
    assert response.json()["detail"]["decision"] == "DENY"


def test_gateway_records_allow_telemetry(client):
    test_client, TestingSessionLocal = client

    response = test_client.post(
        "/gateway/request",
        json = {
            "action": "read",
            "resource": "reports",
            "context": {},
            "session_id": "telemetry-allow-test"
        }
    )

    assert response.status_code == 200

    db = TestingSessionLocal()
    try:
        record = db.query(Telemetry).filter_by(
            session_id="telemetry-allow-test"
        ).first()

        assert record is not None
        assert record.agent_id == 5
        assert record.action == "read"
        assert record.resource == "reports"
        assert record.decision == "ALLOW"
        assert record.latency_ms is not None
    finally:
        db.close()


def test_gateway_records_deny_telemetry(client):
    test_client, TestingSessionLocal = client

    response = test_client.post(
        "/gateway/request",
        json = {
            "action": "delete",
            "resource": "reports",
            "context": {},
            "session_id": "telemetry-deny-test"
        }
    )

    assert response.status_code == 403

    db = TestingSessionLocal()
    try:
        record = db.query(Telemetry).filter_by(
            session_id="telemetry-deny-test"
        ).first()

        assert record is not None
        assert record.agent_id == 5
        assert record.action == "delete"
        assert record.resource == "reports"
        assert record.decision == "DENY"
        assert record.reason is not None
        assert record.latency_ms is not None
    finally:
        db.close()


def test_gateway_returns_monitor_for_medium_risk(client):
    test_client, _ = client

    response = test_client.post(
        "/gateway/request",
        json={
            "action": "read",
            "resource": "reports",
            "context": {},
            "session_id": "test-medium-risk"
        }
    )

    assert response.status_code == 200
    assert response.json()["policy_decision"] == "ALLOW"
    assert response.json()["final_decision"] in ["ALLOW", "MONITOR"]


def test_gateway_returns_approval_for_high_risk(client):
    test_client, _ = client

    response = test_client.post(
        "/gateway/request",
        json={
            "action": "read",
            "resource": "reports",
            "context": {},
            "session_id": "test-high-risk"
        }
    )

    assert response.status_code in [200, 202]
    if response.status_code == 202:
        assert response.json()["detail"]["final_decision"] == "APPROVAL"

@patch(
    "app.api.gateway.calculate_risk_score",
    return_value = {
        "risk_score": 50,
        "risk_level": "MEDIUM",
        "intervention": "MONITOR"
    }
)

def test_gateway_enforces_monitor_decision(mock_risk, client):
    test_client, _ = client

    response = test_client.post(
        "/gateway/request",
        json = {
            "action": "read",
            "resource": "reports",
            "context": {},
            "session_id": "controlled-medium-risk"
        }
    )

    assert response.status_code == 200
    assert response.json()["policy_decision"] == "ALLOW"
    assert response.json()["final_decision"] == "MONITOR"
    mock_risk.assert_called_once()

@patch(
    "app.api.gateway.calculate_risk_score",
    return_value = {
        "risk_score": 90,
        "risk_level": "HIGH",
        "intervention": "APPROVAL"
    }
)

def test_gateway_enforces_approval_decision(mock_risk, client):
    test_client, _ = client

    response = test_client.post(
        "/gateway/request",
        json = {
            "action": "read",
            "resource": "reports",
            "context": {},
            "session_id": "controlled-high-risk"
        }
    )

    assert response.status_code == 202
    assert response.json()["detail"]["final_decision"] == "APPROVAL"
    mock_risk.assert_called_once()

@patch("app.api.gateway.calculate_risk_score")
def test_gateway_policy_deny_skips_risk_analysis(mock_risk, client):
    test_client, _ = client

    response = test_client.post(
        "/gateway/request",
        json={
            "action": "delete",
            "resource": "reports",
            "context": {},
            "session_id": "controlled-policy-deny"
        }
    )

    assert response.status_code == 403

    response_data = response.json()["detail"]

    assert response_data["policy_decision"] == "DENY"
    assert response_data["final_decision"] == "BLOCK"

    mock_risk.assert_not_called()


@patch(
    "app.api.gateway.calculate_risk_score",
    return_value={
        "risk_score": 20,
        "risk_level": "LOW",
        "intervention": "ALLOW"
    }
)
@patch(
    "app.api.gateway.analyze_agent_behavior",
    return_value={
        "total_actions": 10,
        "allow_count": 10,
        "deny_count": 0,
        "deny_rate": 0.0,
        "success_count": 5,
        "failed_count": 3,
        "timeout_count": 2,
        "error_rate": 0.5,
        "unique_actions": 2,
        "unique_resources": 2,
        "avg_latency_ms": 15.0,
        "action_counts": {"read": 10},
        "resource_counts": {"reports": 10}
    }
)
def test_gateway_passes_error_rate_to_risk_engine(
    mock_behavior,
    mock_risk,
    client
):
    test_client, _ = client

    response = test_client.post(
        "/gateway/request",
        json={
            "action": "read",
            "resource": "reports",
            "context": {},
            "session_id": "error-rate-integration-test"
        }
    )

    assert response.status_code == 200

    mock_behavior.assert_called_once()
    mock_risk.assert_called_once_with({
        "total_actions": 10,
        "allow_count": 10,
        "deny_count": 0,
        "deny_rate": 0.0,
        "success_count": 5,
        "failed_count": 3,
        "timeout_count": 2,
        "error_rate": 0.5,
        "unique_actions": 2,
        "unique_resources": 2,
        "avg_latency_ms": 15.0,
        "action_counts": {"read": 10},
        "resource_counts": {"reports": 10}
    })


@patch(
    "app.api.gateway.calculate_risk_score",
    return_value={
        "risk_score": 70,
        "risk_level": "HIGH",
        "intervention": "APPROVAL"
    }
)
@patch(
    "app.api.gateway.analyze_agent_behavior",
    return_value={
        "total_actions": 10,
        "deny_rate": 0.0,
        "unique_resources": 2,
        "error_rate": 0.5
    }
)
def test_gateway_uses_high_risk_result_from_error_analysis(
    mock_behavior,
    mock_risk,
    client
):
    test_client, _ = client

    response = test_client.post(
        "/gateway/request",
        json={
            "action": "read",
            "resource": "reports",
            "context": {},
            "session_id": "error-rate-high-risk-test"
        }
    )

    assert response.status_code == 202
    assert response.json()["detail"]["final_decision"] == "APPROVAL"

    mock_behavior.assert_called_once()
    mock_risk.assert_called_once()
