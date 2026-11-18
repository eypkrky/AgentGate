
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
