
from types import SimpleNamespace

import pytest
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
        connect_args={"check_same_thread": False},
        poolclass=StaticPool
    )

    TestingSessionLocal = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=engine
    )

    Base.metadata.create_all(bind=engine)

    agent = SimpleNamespace(
        id=5,
        name="TelemetryTestAgent",
        role="viewer",
        is_active=True
    )

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_current_agent] = lambda: agent
    app.dependency_overrides[get_db] = override_get_db

    db = TestingSessionLocal()

    sample_records = [
        Telemetry(
            agent_id=5,
            session_id="session-001",
            action="read",
            resource="reports",
            decision="ALLOW",
            reason="Allowed"
        ),
        Telemetry(
            agent_id=5,
            session_id="session-001",
            action="delete",
            resource="reports",
            decision="DENY",
            reason="Denied"
        ),
        Telemetry(
            agent_id=5,
            session_id="session-002",
            action="delete",
            resource="reports",
            decision="DENY",
            reason="Denied"
        ),
        Telemetry(
            agent_id=10,
            session_id="other-agent-session",
            action="read",
            resource="reports",
            decision="ALLOW",
            reason="Allowed"
        )
    ]

    db.add_all(sample_records)
    db.commit()
    db.close()

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def test_list_all_agent_telemetry(client):
    response = client.get("/telemetry/")

    assert response.status_code == 200
    assert response.json()["total_returned"] == 3


def test_filter_telemetry_by_allow(client):
    response = client.get(
        "/telemetry/",
        params={"decision": "ALLOW"}
    )

    assert response.status_code == 200
    assert response.json()["total_returned"] == 1
    assert response.json()["records"][0]["decision"] == "ALLOW"


def test_filter_telemetry_by_deny(client):
    response = client.get(
        "/telemetry/",
        params={"decision": "DENY"}
    )

    assert response.status_code == 200
    assert response.json()["total_returned"] == 2

    for record in response.json()["records"]:
        assert record["decision"] == "DENY"


def test_filter_telemetry_by_action(client):
    response = client.get(
        "/telemetry/",
        params={"action": "delete"}
    )

    assert response.status_code == 200
    assert response.json()["total_returned"] == 2

    for record in response.json()["records"]:
        assert record["action"] == "delete"


def test_filter_telemetry_by_session(client):
    response = client.get(
        "/telemetry/",
        params={"session_id": "session-001"}
    )

    assert response.status_code == 200
    assert response.json()["total_returned"] == 2

    for record in response.json()["records"]:
        assert record["session_id"] == "session-001"


def test_invalid_decision_is_rejected(client):
    response = client.get(
        "/telemetry/",
        params={"decision": "MAYBE"}
    )

    assert response.status_code == 400


def test_agent_cannot_see_other_agents_telemetry(client):
    response = client.get("/telemetry/")

    assert response.status_code == 200

    for record in response.json()["records"]:
        assert record["agent_id"] == 5
