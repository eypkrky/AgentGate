"""Local PreToolUse contract tests. No live model, account, or user profile."""

import json
import os
import secrets
import shutil
import subprocess
import sys
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from test_workspace import BASE
from test_workspace import env as env

from app.product import guard_hook as hook
from app.product import guard_setup as setup
from app.product.agent_watch import AgentWatch
from app.product.store import FirewallRule, Installation

PATH = "/v1/local-agents/check"


def event(client, tool, args):
    if client == "antigravity":
        return {"hookEventName": "PreToolUse", "toolCall": {"name": tool, "args": args}}
    return {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": args}


@pytest.mark.parametrize("client", hook.CLIENTS)
def test_guard_matches_exact_bridge_without_auto_approval(client):
    prefix = "mcp_agentgate_" if client == "antigravity" else "mcp__agentgate__"

    def classify(name, args):
        return hook.classify(client, event(client, name, args))

    for name in hook.BRIDGE:
        assert classify(prefix + name, {}) == name
        assert classify(prefix + name + "_more", {}) == "other"
        assert classify(prefix + name, {"path": "x"}) == "invalid"
    assert classify(prefix + "grant_" + "f" * 12, {"q": 1}) == "request_action"
    assert classify(prefix + "grant_abcd", {}) == "other"
    assert (
        classify(prefix + "check_request", {"request_id": "0" * 32}) == "check_action"
    )
    assert classify(prefix + "check_request", {"request_id": "no"}) == "invalid"
    assert classify(prefix + "request_action", {"text": "taslak"}) == "request_action"
    assert classify(prefix + "request_action", {"text": "ğ" * 32769}) == "invalid"
    assert classify("mcp__other__request_action", {}) == "other"
    assert classify("call_mcp_tool", {}) == "other"
    assert classify("Read", {}) == "file"
    assert classify("apply_patch", {}) == "file"
    assert classify("run_command", {}) == "shell"
    assert classify("WebFetch", {}) == "network"
    assert classify("Bash", "bad") == "invalid"
    assert hook.classify(client, {}) == "invalid"
    assert hook.verdict(client, None) == (
        {"decision": "allow"} if client == "antigravity" else {}
    )


def test_antigravity_tool_summary_is_metadata_only():
    name = "mcp_agentgate_request_action"
    summary = {"toolSummary": "Request assigned AgentGate action"}

    def classify(tool, args):
        return hook.classify("antigravity", event("antigravity", tool, args))

    assert classify(name, summary) == "request_action"
    assert classify(name, {**summary, "text": "taslak"}) == "request_action"
    assert classify(name, {**summary, "path": "x"}) == "invalid"
    assert classify(name, {"toolSummary": {"path": "x"}}) == "invalid"
    assert classify("mcp_other_request_action", summary) == "other"
    assert classify("call_mcp_tool", summary) == "other"
    assert classify("write_file", summary) == "file"
    assert classify("run_command", summary) == "shell"
    assert summary == {"toolSummary": "Request assigned AgentGate action"}
    for client in ("codex", "claude"):
        assert (
            hook.classify(
                client, event(client, "mcp__agentgate__request_action", summary)
            )
            == "invalid"
        )


@pytest.mark.parametrize("client", hook.CLIENTS)
def test_standalone_hook_denies_corrupt_or_offline_and_never_echoes_input(
    client, tmp_path
):
    script = tmp_path / "app/product/guard_hook.py"
    script.parent.mkdir(parents=True)
    shutil.copyfile(setup.SCRIPT, script)
    for raw in [
        b"{",
        b"\xff",
        b'{"a":1,"a":2}',
        b"x" * (hook.LIMIT + 1),
        json.dumps(event(client, "Write", {"text": "private-payload"})).encode(),
    ]:
        result = subprocess.run(
            [sys.executable, "-I", "-S", "-B", str(script), client],
            input=raw,
            capture_output=True,
            timeout=5,
            check=True,
        )
        data = json.loads(result.stdout)
        assert not result.stderr and b"private-payload" not in result.stdout
        if client == "antigravity":
            assert data["decision"] == "deny"
        else:
            assert data["hookSpecificOutput"]["permissionDecision"] == "deny"


@pytest.mark.parametrize("client", hook.CLIENTS)
def test_profile_roundtrip_and_existing_settings(tmp_path, client):
    dest = setup.target(client, tmp_path)
    key_file = tmp_path / "app/.local/guard.key"

    def configure(action):
        return setup.configure(action, client, dest, key_path=key_file)

    assert not dest.exists()
    configure("install")
    key = hook.read_key(key_file)
    configure("install")
    assert key == hook.read_key(key_file)
    assert "Tanım mevcut" in configure("status")
    assert json.loads(dest.read_bytes()) == json.loads(configure("show"))
    assert key.hex() not in dest.read_text(encoding="utf-8")
    key_file.unlink()
    assert "anahtarı eksik" in configure("status")
    configure("remove")
    assert not dest.exists()
    dest.write_bytes(b'{"existing":true}')
    for action in ("remove", "install"):
        with pytest.raises(ValueError):
            configure(action)
    assert dest.read_bytes() == b'{"existing":true}'


def test_reject_config_links_and_invalid_paths(tmp_path):
    with pytest.raises(ValueError):
        setup.definition("codex", tmp_path / "something&else" / "guard_hook.py")
    (tmp_path / "other").mkdir()
    try:
        (tmp_path / ".codex").symlink_to(tmp_path / "other", target_is_directory=True)
    except OSError:
        pytest.skip("No permission to create directory symlinks")
    with pytest.raises(ValueError):
        setup.target("codex", tmp_path)


def test_signed_preflight_authorization_policy_and_privacy(env, tmp_path, monkeypatch):
    path = tmp_path / "guard.key"
    setup.pair(path)
    key = hook.read_key(path)
    local = TestClient(
        env.app,
        base_url=BASE,
        client=("127.0.0.1", 43333),
        headers={"X-AgentGate": "1"},
    )

    def send(category, nonce=None, secret=key):
        nonce = nonce or secrets.token_hex(16)
        response = local.post(
            PATH,
            json={"client": "codex", "category": category, "nonce": nonce},
            headers={
                "X-Guard": hook.signature(secret, "request", "codex", category, nonce)
            },
        )
        if response.is_success:
            data = response.json()
            assert data["proof"] == hook.signature(
                key, "reply", "codex", category, nonce, data["decision"]
            )
        return response

    assert send("file").status_code == 404
    watch = env.app.state.agent_watch = AgentWatch(scan=lambda _: {}, key_path=path)
    assert send("file", secret=b"bad").status_code == 403
    assert send("raw text").status_code == 422
    assert not watch.status()["decisions"]
    nonce = secrets.token_hex(16)
    assert send("shell", nonce).json()["decision"] == "block"
    assert send("shell", nonce).status_code == 409
    assert send("file").json()["decision"] == "block"
    assert send("other").json()["decision"] == "block"
    for category in hook.BRIDGE:
        assert send(category).json()["decision"] == "pass"
    with env.sessions() as db:
        db.add(
            FirewallRule(
                name="no-pass",
                action="BLOCK",
                tool_pattern="guard.*",
                resource_pattern="codex",
            )
        )
        db.commit()
    assert send("check_action").json()["decision"] == "block"
    with env.sessions() as db:
        db.query(FirewallRule).filter_by(name="no-pass").delete()
        db.get(Installation, 1).paused = True
        db.commit()
    assert send("check_action").json()["decision"] == "block"
    env.source.fetch.assert_not_called()
    local.cookies.update(env.admin.cookies)
    state = local.get("/v1/local-agents").json()
    assert nonce not in str(state) and key.hex() not in str(state)
    assert state["decisions"][0]["category"] == "check_action"
    assert all(
        set(x) == {"client", "category", "decision", "time"} for x in state["decisions"]
    )

    with env.sessions() as db:
        db.get(Installation, 1).paused = False
        db.commit()

    connection = Mock()
    monkeypatch.setattr(hook.http.client, "HTTPConnection", lambda *a, **kw: connection)

    def forward(method, path, body, headers):
        assert "private-text" not in body and set(json.loads(body)) == {
            "client",
            "category",
            "nonce",
        }
        response = local.request(method, path, content=body, headers=headers)
        connection.getresponse.return_value.status = response.status_code
        connection.getresponse.return_value.read.return_value = response.content

    connection.request.side_effect = forward
    for client in hook.CLIENTS:
        prefix = "mcp_agentgate_" if client == "antigravity" else "mcp__agentgate__"
        for tool, allowed in [(prefix + "request_action", True), ("Write", False)]:
            raw = json.dumps(event(client, tool, {"text": "private-text"})).encode()
            assert hook.evaluate(client, raw, path=path) == hook.verdict(
                client, None if allowed else hook.DENIAL
            )
        assert watch.status()["decisions"][0]["client"] == client
    connection.request.side_effect = None
    connection.request.reset_mock()
    wrong_format = json.dumps(event("antigravity", "run_command", {})).encode()
    assert hook.evaluate("codex", wrong_format, path=path) == hook.verdict(
        "codex", hook.DENIAL
    )
    connection.request.assert_not_called()
    raw = json.dumps(event("codex", "mcp__agentgate__check_action", {})).encode()
    for body in [
        b'{"decision":"pass","proof":"bad"}',
        b"{}" + b" " * 1024,
        b'{"a":1,"a":2}',
    ]:
        connection.getresponse.return_value.read.return_value = body
        assert hook.evaluate("codex", raw, path=path) == hook.verdict(
            "codex", hook.UNAVAILABLE
        )
    connection.request.side_effect = TimeoutError
    assert hook.evaluate("codex", raw, path=path) == hook.verdict(
        "codex", hook.UNAVAILABLE
    )


@pytest.mark.skipif(sys.platform != "win32", reason="Windows client command")
@pytest.mark.parametrize("client", ["codex", "antigravity"])
def test_windows_command_and_missing_interpreter_fallback(tmp_path, client):
    for script in (
        setup.SCRIPT,
        tmp_path / "missing runtime" / "app/product/guard_hook.py",
    ):
        if script != setup.SCRIPT:
            script.parent.mkdir(parents=True)
            shutil.copyfile(
                setup.SCRIPT.with_name("guard.cmd"), script.with_name("guard.cmd")
            )
        spec = setup.definition(client, script)
        command = spec["agentgate" if client == "antigravity" else "hooks"][
            "PreToolUse"
        ][0]["hooks"][0]["command"]
        result = subprocess.run(
            os.environ["COMSPEC"] + ' /d /s /c "' + command + '"',
            input=b"{",
            capture_output=True,
            check=True,
            timeout=8,
        )
        data = json.loads(result.stdout)
        if client == "antigravity":
            assert data["decision"] == "deny"
        else:
            assert data["hookSpecificOutput"]["permissionDecision"] == "deny"
