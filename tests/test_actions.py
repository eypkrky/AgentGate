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
