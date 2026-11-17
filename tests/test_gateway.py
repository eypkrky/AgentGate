import pytest
from types import SimpleNamespace
from fastapi.testclient import TestClient
from app.main import app
from app.core.dependencies import get_current_agent

@pytest.fixture
def client():
    test_agent = SimpleNamespace(id = 5, name = "GatewayTestAgent", role = "viewer", is_active = True)

    app.dependency_overrides[get_current_agent] = lambda: test_agent

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()

def test_gateway_allows_authorized_request(client):
    response = client.post(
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
    response = client.post(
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
    response = client.post(
        "/gateway/request",
        json = {
            "action": " read",
            "resource": "payments",
            "context": {},
            "session_id": "test-session-003"
        }
    )

    assert response.status_code == 403
    assert response.json()["detail"]["decision"] == "DENY"