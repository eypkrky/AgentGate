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
