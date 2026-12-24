"""Adapter and API together, using real authorization and separate test sessions."""

from unittest.mock import Mock

import httpx
import pytest
from test_actions import command as command
from test_actions import delegated, grant, review_as
from test_actions import desktop as desktop
from test_workspace import env as env

pytest.importorskip("mcp")
from examples.desktop_mcp import BoundAction


def adapter(e, assignment, tool):
    secret = e.admin.post("/v1/agents/" + e.agent + "/rotate").json()["key"]
    return BoundAction(delegated(e, secret, assignment), e.agent, assignment, tool)


def test_bound_mcp_command(command):
    e = command
    gateway = adapter(e, e.grant, "process.run")
    assert gateway.call("check_action", {})["stage"] == "NO_REQUEST"
    assert (
        gateway.call("request_action", {"command": "other"})["stage"]
        == "INVALID_REQUEST"
    )
    assert gateway.call("approve", {})["stage"] == "INVALID_REQUEST"
    pending = gateway.call("request_action", {})
    assert pending["stage"] == "WAITING"
    assert gateway.call("request_action", {}) == pending
    assert gateway.call("execute_approved", {}) == pending
    e.process.assert_not_called()
    assert review_as(e.lead, pending["request"]).status_code == 200
    assert gateway.call("check_action", {})["stage"] == "READY"
    assert gateway.call("execute_approved", {})["text"].startswith("Python ")
    assert "text" not in gateway.call("execute_approved", {})
    e.process.assert_called_once()
    e.staff.post("/v1/logout")
    assert gateway.call("request_action", {})["stage"] == "UNAVAILABLE"


def test_missing_response_keeps_original_request_key(desktop):
    e = desktop
    gateway = adapter(e, grant(e), "files.read")
    post = gateway.client.post
    keys = []

    def unreliable(*args, **kwargs):
        keys.append(kwargs["headers"]["Idempotency-Key"])
        result = post(*args, **kwargs)
        if len(keys) == 1:
            raise httpx.ReadTimeout("sensitive details")
        return result

    gateway.client.post = Mock(side_effect=unreliable)
    lost = gateway.call("request_action", {})
    assert lost["stage"] == "UNAVAILABLE" and "sensitive" not in str(lost)
    replay = gateway.call("request_action", {})
    assert replay["stage"] == "SUCCESS" and "text" not in replay
    assert keys[0] == keys[1]
    assert gateway.call("request_action", {})["text"] == "Çalışma notu"
    assert keys[2] != keys[1]
    assert "text" not in gateway.call("check_action", {})


@pytest.mark.parametrize("tool", ["files.create", "files.update"])
def test_mcp_proposes_only_text(desktop, tool):
    from test_file_actions import approve

    from app.product.desktop import text_creator, text_updater
    from app.product.tools import Registry

    e = desktop
    target = e.folder / "first.md"
    if tool == "files.update":
        target.write_bytes(b"Original")
    e.app.state.registry = Registry([text_creator(e.folder), text_updater(e.folder)])
    _, e.lead = e.create("lead", "reviewer")
    gateway = adapter(e, grant(e, tool, "first.md"), tool)
    assert (
        gateway.call("request_action", {"path": "other.md", "text": "A"})["stage"]
        == "INVALID_REQUEST"
    )
    assert gateway.call("request_action", {})["stage"] == "INVALID_REQUEST"
    pending = gateway.call("request_action", {"text": "A"})
    assert pending["stage"] == "WAITING"
    assert gateway.call("request_action", {"text": "B"}) == pending
    if tool == "files.update":
        assert target.read_bytes() == b"Original"
    else:
        assert not target.exists()
    assert "Original" not in str(gateway.call("check_action", {}))
    assert approve(e, pending["request"]).status_code == 200
    assert gateway.call("execute_approved", {"text": "B"})["stage"] == "INVALID_REQUEST"
    assert gateway.call("execute_approved", {})["stage"] == "SUCCESS"
    assert (e.folder / "first.md").read_bytes() == b"A"


def test_mcp_delete_has_no_arguments_or_restore_access(desktop):
    from test_file_actions import approve

    from app.product.quarantine import delete_tool
    from app.product.tools import Registry

    e = desktop
    e.app.state.registry = Registry([delete_tool(e.folder)])
    _, e.lead = e.create("lead", "reviewer")
    gateway = adapter(e, grant(e, "files.delete", e.file.name), "files.delete")
    assert (
        gateway.call("request_action", {"path": "test.txt"})["stage"]
        == "INVALID_REQUEST"
    )
    assert gateway.call("restore", {})["stage"] == "INVALID_REQUEST"
    pending = gateway.call("request_action", {})
    assert pending["stage"] == "WAITING" and "text" not in pending
    assert gateway.call("execute_approved", {}) == pending
    assert e.file.exists()
    assert approve(e, pending["request"]).status_code == 200
    assert gateway.call("execute_approved", {})["stage"] == "SUCCESS"
    assert not e.file.exists()
    assert gateway.client.get("/v1/quarantine").status_code == 403
