from unittest.mock import Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api import gateway, panel
from app.database.database import get_db
from app.database.models import Telemetry
from app.database.setup import prepare_database
from app.services import risk_adapter
from app.services.local_agent import ToolCall


@pytest.fixture
def client(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    prepare_database(engine)
    session = sessionmaker(bind=engine)
    monkeypatch.setattr(panel, "agent_keys", {})
    monkeypatch.setattr(risk_adapter, "scorer", risk_adapter.demo_score)
    with session() as db:
        panel.prepare_demo(db)

    def database():
        with session() as db:
            yield db

    app = FastAPI()
    app.include_router(panel.router)
    app.include_router(gateway.router)
    app.dependency_overrides[get_db] = database
    with TestClient(app) as test:
        assert test.get("/panel/state").status_code == 401
        test.headers["X-Panel-Key"] = panel.panel_key
        yield test
    engine.dispose()


@pytest.mark.parametrize(
    "count,expected",
    [
        (19, "ALLOW"),
        (20, "MONITOR"),
        (99, "MONITOR"),
        (100, "APPROVAL"),
        (499, "APPROVAL"),
        (500, "BLOCK"),
    ],
)
def test_external_module_cannot_remove_floor(client, monkeypatch, count, expected):
    low = {"risk_score": 0, "risk_level": "LOW", "intervention": "ALLOW"}
    monkeypatch.setattr(risk_adapter, "scorer", Mock(return_value=low))
    result = run(client, monkeypatch, 2, "export_orders", count).json()
    assert result["final_decision"] == expected
    assert bool(result.get("execution")) == (count < 100)
    event = client.get("/panel/state").json()["events"][0]
    assert event["reason"] == result["risk"]["explanation"]
    assert "task" not in event["context"]


def test_disabled_agent_never_plans(client, monkeypatch):
    client.patch("/panel/agents/1", json={"role": "support", "is_active": False})
    planner = Mock()
    monkeypatch.setattr(panel, "plan_task", planner)
    assert (
        client.post("/panel/run", json={"agent_id": 1, "task": "test"}).status_code
        == 403
    )
    planner.assert_not_called()


def test_disabled_during_planning(client, monkeypatch):
    def plan(task):
        client.patch("/panel/agents/1", json={"role": "support", "is_active": False})
        return "test", ToolCall(tool="read_orders", count=1)

    monkeypatch.setattr(panel, "plan_task", plan)
    assert (
        client.post("/panel/run", json={"agent_id": 1, "task": "test"}).status_code
        == 403
    )


def run(client, monkeypatch, agent_id, tool, count):
    call = ToolCall(tool=tool, count=count)
    monkeypatch.setattr(panel, "plan_task", lambda task: ("test", call))
    return client.post("/panel/run", json={"agent_id": agent_id, "task": "test"})


@pytest.mark.parametrize(
    "agent,tool,count,expected",
    [
        (1, "read_orders", 3, "ALLOW"),
        (1, "read_customers", 5, "MONITOR"),
        (1, "read_customers", 50, "BLOCK"),
        (1, "export_customers", 10, "BLOCK"),
        (2, "export_orders", 100, "APPROVAL"),
        (2, "export_customers", 500, "BLOCK"),
    ],
)
def test_decisions(client, monkeypatch, agent, tool, count, expected):
    response = run(client, monkeypatch, agent, tool, count).json()
    assert response["final_decision"] == expected
    assert ("execution" in response) == (expected in ("ALLOW", "MONITOR"))
    state = client.get("/panel/state").json()
    assert state["events"][0]["final_decision"] == expected
    assert "api_key" not in str(state)


def test_approval_rechecks_live_policy_and_runs_only_once(client, monkeypatch):
    event = run(client, monkeypatch, 2, "export_orders", 100).json()
    url = f"/panel/reviews/{event['event_id']}?approve=true"
    rule = client.post(
        "/panel/rules",
        json={
            "action": "export",
            "role": "finance",
            "resource": "orders",
            "min_count": 90,
            "effect": "DENY",
        },
    ).json()
    assert client.post(url).status_code == 409
    client.put(f"/panel/rules/{rule['id']}?enabled=false")
    result = client.post(url).json()["execution"]["result"]
    assert len(result["csv"].splitlines()) == 101
    assert client.post(url).status_code == 409
    assert client.get("/panel/state").json()["events"][0]["review"] == "APPROVED"


def test_disabled_agent_and_rejected_approval(client, monkeypatch):
    event = run(client, monkeypatch, 2, "export_orders", 100).json()
    client.patch("/panel/agents/2", json={"role": "finance", "is_active": False})
    assert run(client, monkeypatch, 2, "read_orders", 3).status_code == 403
    url = f"/panel/reviews/{event['event_id']}"
    assert client.post(url + "?approve=true").status_code == 409
    assert client.post(url + "?approve=false").json()["execution"] is None
    assert client.post(url + "?approve=true").status_code == 409


def test_external_scorer_receives_features_and_fails_closed(client, monkeypatch):
    scorer = Mock(
        return_value={
            "risk_score": 82,
            "risk_level": "HIGH",
            "intervention": "APPROVAL",
        }
    )
    monkeypatch.setattr(risk_adapter, "scorer", scorer)
    run(client, monkeypatch, 1, "export_orders", 1)
    scorer.assert_not_called()
    assert (
        run(client, monkeypatch, 1, "read_orders", 3).json()["final_decision"]
        == "APPROVAL"
    )
    features = scorer.call_args.args[0]
    assert features["deny_count"] == 1
    assert features["request"]["count"] == 3
    scorer.return_value = {}
    failure = run(client, monkeypatch, 1, "read_orders", 3).json()
    assert failure["final_decision"] == "BLOCK"
    assert "execution" not in failure


def test_upgrade_preserves_old_events(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with engine.begin() as conn:
        conn.exec_driver_sql("""CREATE TABLE telemetry (
            id INTEGER PRIMARY KEY, agent_id INTEGER, session_id TEXT,
            action TEXT, resource TEXT, decision TEXT, reason TEXT,
            timestamp DATETIME, latency_ms FLOAT, context JSON)""")
        conn.exec_driver_sql(
            "INSERT INTO telemetry(id, agent_id, decision) VALUES (7, 2, 'DENY')"
        )
    prepare_database(engine)
    prepare_database(engine)
    with sessionmaker(bind=engine)() as db:
        event = db.get(Telemetry, 7)
        assert event.decision == "DENY"
        assert event.execution_status == "NOT_EXECUTED"
        assert event.review is None
    engine.dispose()


@pytest.mark.parametrize(
    "count,decision", [(1, "ALLOW"), (20, "MONITOR"), (100, "APPROVAL"), (500, "BLOCK")]
)
def test_api_panel_same_decisions(client, monkeypatch, count, decision):
    panel_job = run(client, monkeypatch, 2, "export_orders", count).json()
    api = client.post(
        "/gateway/request",
        headers={"X-Agent-Key": panel.agent_keys[2]},
        json={
            "action": "export",
            "resource": "orders",
            "context": {"count": count},
            "session_id": "test",
        },
    )
    payload = api.json().get("detail", api.json())
    assert panel_job["final_decision"] == payload["final_decision"] == decision
    assert payload["risk"]["reason_code"] == panel_job["risk"]["reason_code"]
