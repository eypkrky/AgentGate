"""Exercise the same gateway for every tool, including denials before dispatch."""

import secrets
from unittest.mock import Mock

import pytest
from test_workspace import env as env

from app.product.tools import Registry, order_tool


def call(env, tool, assignment=None, *, client=None, agent=None, key=None, **extra):
    return (client or env.staff).post(
        "/v1/requests",
        headers={"Idempotency-Key": key or secrets.token_hex(16)},
        json={
            "agent": agent or env.agent,
            "assignment": assignment or env.ref,
            "tool": tool,
            **extra,
        },
    )


def test_registry_has_no_fallback_and_never_executes_during_lookup():
    source = Mock()
    tool = order_tool(lambda: source)
    with pytest.raises(ValueError):
        Registry([tool, tool])
    registry = Registry([tool])
    assert registry.bind("orders.get_status", "test", "42")
    assert registry.bind("orders.get_status", "test", "0") is None
    assert registry.bind("orders.delete", "test", "42") is None
    source.fetch.assert_not_called()


def test_unsupported_action_is_denied_before_planning(env):
    denied = call(
        env, "files.delete", task="delete", arguments={"path": "private-file.txt"}
    )
    assert denied.status_code == 403
    assert denied.json()["decision"] == "BLOCK"
    assert denied.json()["tool"] == "files.delete"
    detail = env.admin.get("/v1/requests/" + denied.json()["id"])
    assert "private-file.txt" not in detail.text
    assert call(env, "orders.get_status", arguments={"id": 1234}).status_code == 403
    env.source.fetch.assert_not_called()
    env.planner.assert_not_called()
    ok = env.run()
    assert ok.status_code == 200 and ok.json()["tool"] == "orders.get_status"
    env.source.fetch.assert_called_once_with(42)


@pytest.fixture
def desktop(env, tmp_path):
    from app.product.desktop import text_reader
    from app.product.tools import Registry

    env.folder = tmp_path / "docs"
    env.file = env.folder / "notlar.txt"
    env.reader = text_reader(env.folder)
    env.app.state.registry = Registry(
        [order_tool(lambda: env.app.state.source), env.reader]
    )
    env.file.write_text("Çalışma notu", encoding="utf8")
    return env


def grant(env, tool="files.read", resource="notlar.txt", **kwargs):
    result = env.admin.post(
        "/v1/grants",
        json={"agent": env.agent, "tool": tool, "resource": resource, **kwargs},
    )
    assert result.status_code == 200, result.text
    return result.json()["id"]


def test_exact_file_grant_and_privacy(desktop):
    e = desktop
    g = grant(e)
    assert call(e, "files.read").status_code == 403
    assert call(e, "orders.get_status", g).status_code == 403
    assert call(e, "files.read", g, arguments={"path": "other.txt"}).status_code == 403
    assert call(e, "files.read", g, task="read").status_code == 403
    agent2 = e.admin.post("/v1/agents", json={"name": "Second", "owner": e.uid}).json()[
        "id"
    ]
    assert call(e, "files.read", g, agent=agent2).status_code == 403
    key = secrets.token_hex(16)
    ok = call(e, "files.read", g, key=key)
    assert ok.status_code == 200, ok.text
    data = ok.json()
    assert data["decision"] == "MONITOR" and data["result"]["text"] == "Çalışma notu"
    assert "result" not in call(e, "files.read", g, key=key).json()
    assert (
        call(e, "files.read", g, key=key, arguments={"path": "other.txt"}).status_code
        == 409
    )
    detail = e.admin.get("/v1/requests/" + data["id"]).text
    assert "Çalışma notu" not in detail and str(e.folder) not in detail
    assert e.staff.get("/v1/state").json()["grants"][0]["resource"] == "notlar.txt"
    assert e.admin.post("/v1/grants/" + g + "/revoke").status_code == 200
    assert call(e, "files.read", g).status_code == 403
    e.source.fetch.assert_not_called()
    e.planner.assert_not_called()


def test_admin_only_valid_single_target(desktop):
    e = desktop
    body = {"tool": "files.read", "agent": e.agent, "resource": "notlar.txt"}
    assert e.staff.post("/v1/grants", json=body).status_code == 403
    for path in (
        "../other.txt",
        "C:\\logs.txt",
        "a/a.txt",
        "con.txt",
        ".env",
        "a.txt:stream",
        "b.cmd",
        "a.txt.md",
    ):
        assert (
            e.admin.post("/v1/grants", json={**body, "resource": path}).status_code
            == 422
        )
    assert (
        e.admin.post("/v1/grants", json={**body, "tool": "other.read"}).status_code
        == 422
    )
    assert (
        e.admin.post(
            "/v1/grants", json={**body, "tool": "orders.get_status", "resource": "2"}
        ).status_code
        == 422
    )
    g = grant(e, review=True)
    assert e.admin.post("/v1/grants", json=body).status_code == 409
    waiting = call(e, "files.read", g)
    assert waiting.status_code == 202 and "result" not in waiting.json()
    assert e.admin.post("/v1/grants/" + g + "/revoke").status_code == 200
    assert (
        e.staff.get("/v1/requests/" + waiting.json()["id"]).json()["stage"]
        == "CANCELLED"
    )


def test_file_limits_and_link_rejection(desktop):
    import os

    e = desktop
    g = grant(e)
    for content in (b"a" * 65537, b"a\0", b"\xff"):
        e.file.write_bytes(content)
        failed = call(e, "files.read", g)
        assert failed.status_code == 503 and failed.json()["code"] == "FILE_INVALID"
    outside = e.folder.parent / "elsewhere.txt"
    outside.write_text("outside", encoding="utf8")
    e.file.unlink()
    os.link(outside, e.file)
    assert call(e, "files.read", g).json()["code"] == "FILE_DENIED"
    e.file.unlink()
    assert call(e, "files.read", g).json()["code"] == "FILE_UNAVAILABLE"


def test_scope_and_expiry_checked_at_execution(desktop):
    from app.product.desktop import text_reader
    from app.product.store import Grant

    e = desktop
    g = grant(e, review=True)
    _, lead = e.create("lead", "reviewer")
    waiting = call(e, "files.read", g).json()
    job = waiting["id"]
    assert (
        lead.post(
            "/v1/reviews/" + job + "/decision",
            json={"version": 1, "approve": True, "reason": "VERIFIED"},
        ).status_code
        == 200
    )
    e.app.state.registry = Registry([text_reader(e.folder.parent / "other")])
    assert e.staff.post("/v1/requests/" + job + "/execute").status_code == 409
    assert call(e, "files.read", g).status_code == 403
    e.app.state.registry = Registry([e.reader])
    with e.sessions() as db:
        db.get(Grant, g).expiry = 1
        db.commit()
    assert call(e, "files.read", g).status_code == 403


@pytest.fixture
def command(desktop, monkeypatch):
    from app.product import desktop as host

    e = desktop
    e.process = Mock(wraps=host.run_process)
    monkeypatch.setattr(host, "run_process", e.process)
    e.app.state.registry = Registry([e.reader, host.command_tool()])
    e.grant = grant(e, "process.run", "python.version", review=False)
    _, e.lead = e.create("lead", "reviewer")
    return e


def review_as(client, job, approve=True):
    return client.post(
        "/v1/reviews/" + job + "/decision",
        json={
            "version": 1,
            "approve": approve,
            "reason": "VERIFIED" if approve else "UNCONFIRMED",
        },
    )


def test_fixed_command_runs_only_once_after_separate_approval(command):
    import sys

    e = command
    assert e.staff.get("/v1/state").json()["grants"][0]["review"] is True
    pending = call(e, "process.run", e.grant)
    job = pending.json()["id"]
    path = "/v1/requests/" + job
    assert pending.status_code == 202 and pending.json()["stage"] == "WAITING"
    assert e.lead.get(path).json()["risk"]["resource"] == "python.version"
    assert review_as(e.staff, job).status_code == 403
    assert e.staff.post(path + "/execute").status_code == 409
    assert review_as(e.lead, job).json()["stage"] == "READY"
    assert e.lead.post(path + "/execute").status_code == 404
    e.process.assert_not_called()
    result = e.staff.post(path + "/execute")
    assert result.status_code == 200, result.text
    assert result.json()["result"]["text"].startswith(
        "Python " + sys.version.split()[0]
    )
    assert "result" not in e.lead.get(path).json()
    assert e.staff.post(path + "/execute").status_code == 409
    e.process.assert_called_once()
    args, kwargs = e.process.call_args
    assert args[0] == [sys.executable, "-I", "-S", "--version"]
    assert not kwargs["shell"] and set(kwargs["env"]) <= {"SystemRoot"}
    e.source.fetch.assert_not_called()


def test_unknown_and_rejected_commands_never_run(command):
    e = command
    body = {"agent": e.agent, "tool": "process.run", "resource": "other --help"}
    assert e.admin.post("/v1/grants", json=body).status_code == 422
    for override in (
        {"args": ["--help"]},
        {"command": "python.platform"},
        {"cwd": "."},
    ):
        assert call(e, "process.run", e.grant, arguments=override).status_code == 403
    assert call(e, "files.read", e.grant).status_code == 403
    job = call(e, "process.run", e.grant).json()["id"]
    assert review_as(e.lead, job, False).json()["stage"] == "REJECTED"
    assert e.staff.post("/v1/requests/" + job + "/execute").status_code == 409
    job = call(e, "process.run", e.grant).json()["id"]
    assert review_as(e.lead, job).status_code == 200
    assert e.admin.post("/v1/grants/" + e.grant + "/revoke").status_code == 200
    assert e.staff.post("/v1/requests/" + job + "/execute").status_code == 409
    e.process.assert_not_called()


def test_process_failure_does_not_expose_details(command):
    import subprocess

    e = command
    job = call(e, "process.run", e.grant).json()["id"]
    assert review_as(e.lead, job).status_code == 200
    e.process.side_effect = subprocess.TimeoutExpired("private info", 4)
    result = e.staff.post("/v1/requests/" + job + "/execute")
    assert result.status_code == 503 and result.json()["code"] == "PROCESS_FAILED"
    assert "private info" not in result.text
    assert e.staff.post("/v1/requests/" + job + "/execute").status_code == 409
    e.process.assert_called_once()


def delegated(e, secret, assignment=None):
    data = {"assignment": assignment} if assignment else {}
    session = e.staff.post("/v1/agents/" + e.agent + "/delegate", json=data)
    assert session.status_code == 200, session.text
    assert 0 < session.json()["expires_in"] <= 300
    client = e.browser()
    client.headers["X-Agent-Key"] = secret
    client.headers["Authorization"] = "Bearer " + session.json()["token"]
    return client


def test_delegation_is_bound_to_one_grant_and_session(desktop):
    e = desktop
    secret = e.admin.post("/v1/agents/" + e.agent + "/rotate").json()["key"]
    g = grant(e)
    other = grant(e, resource="other.txt")
    reader = delegated(e, secret, g)
    old = delegated(e, secret)
    assert call(e, "files.read", g, client=old).status_code == 403
    assert e.run(client=reader).status_code == 403
    assert call(e, "files.read", other, client=reader).status_code == 403
    key = secrets.token_hex(16)
    result = call(e, "files.read", g, client=reader, key=key)
    assert (
        result.status_code == 200 and result.json()["result"]["text"] == "Çalışma notu"
    )
    assert reader.get("/v1/state").status_code == 403
    path = "/v1/requests/" + result.json()["id"]
    assert reader.get(path).status_code == 200
    assert old.get(path).status_code == 404
    assert call(e, "files.read", g, client=old, key=key).status_code == 409
    assert e.admin.post("/v1/grants/" + g + "/revoke").status_code == 200
    assert reader.get(path).status_code == 401
    assert (
        e.staff.post(
            "/v1/agents/" + e.agent + "/delegate", json={"assignment": g}
        ).status_code
        == 403
    )
    assert e.run(client=old).status_code == 200
    assert e.staff.post("/v1/logout").status_code == 200
    assert e.run(client=old).status_code == 401


def test_delegated_approval_never_crosses_tool_scope(command):
    e = command
    secret = e.admin.post("/v1/agents/" + e.agent + "/rotate").json()["key"]
    external = delegated(e, secret, e.grant)
    reader = delegated(e, secret, grant(e))
    job = call(e, "process.run", e.grant, client=external).json()["id"]
    assert review_as(external, job).status_code == 403
    assert review_as(e.lead, job).status_code == 200
    path = "/v1/requests/" + job + "/execute"
    assert reader.post(path).status_code == 404
    assert delegated(e, secret).post(path).status_code == 404
    e.process.assert_not_called()
    assert external.post(path).status_code == 200
    e.process.assert_called_once()


def test_custom_tool_uses_shared_policy_without_order_source(env):
    from fastapi.testclient import TestClient
    from test_workspace import BASE, PASS

    from app.product.main import create_app
    from app.product.source import Orders
    from app.product.tools import Tool
    from app.services.decisions import Control

    lookup = Mock(return_value={"text": "Free"})
    calendar = Tool(
        "calendar.availability",
        "Oda durumunu göster",
        Control("MONITOR", "CALENDAR_READ", "Takvim sorgusu izleniyor."),
        lambda room: room == "meeting-room",
        lookup,
        "calendar-v1",
    )
    # No store backend, order adapter or language model is needed for this tool.
    workspace = create_app(env.sessions, Orders(store="testonly"), tools=[calendar])
    env.admin = TestClient(workspace, base_url=BASE, headers={"X-AgentGate": "1"})
    env.staff = TestClient(workspace, base_url=BASE, headers={"X-AgentGate": "1"})
    for client, name in ((env.admin, "manager"), (env.staff, "staff")):
        assert (
            client.post("/v1/login", json={"name": name, "password": PASS}).status_code
            == 200
        )
    g = grant(env, calendar.name, "meeting-room")
    assert call(env, calendar.name, g, arguments={"room": "hall"}).status_code == 403
    lookup.assert_not_called()
    answer = call(env, calendar.name, g)
    assert answer.json()["decision"] == "MONITOR"
    assert answer.json()["result"] == {"text": "Free"}
    assert env.admin.post("/v1/pause?paused=true").status_code == 200
    assert call(env, calendar.name, g).status_code == 403
    lookup.assert_called_once_with("meeting-room")
