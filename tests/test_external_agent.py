"""External protocol, least-privilege offer projection and broker dispatch."""

import asyncio
import json
from unittest.mock import AsyncMock, patch

import pytest

pytest.importorskip("mcp")
from examples import external_agent as agent
from examples import isolated_agent as host

READ = "files.read on 'notlar.txt' (minimum=MONITOR)."
EDIT = "files.update on 'notlar.txt' (minimum=APPROVAL)."
OTHER = "files.read on 'private.txt' (minimum=MONITOR)."
TASK = "notlar.txt dosyasını oku."


@pytest.mark.parametrize(
    "reply",
    [
        b"",
        b"SELECT -1",
        b"SELECT 1",
        b"SELECT 00",
        b"SELECT 0\nSKIP",
        b"SELECT 0\x00",
        b"SELECT 0 --path a",
        b'{"cmd":"read"}',
        b"\xff",
        b"\x1b[0mSKIP",
    ],
)
def test_fail_closed_on_invalid_protocol(reply):
    with pytest.raises(agent.IsolationError):
        agent.parse_decision(reply, 1)


def test_scoped_public_input_and_local_index_mapping():
    with (
        patch.object(host, "choose", return_value=READ),
        patch.object(agent, "launch", return_value=(b"SELECT 1\r\n", "hash")) as run,
    ):
        assert agent.plan(TASK, [OTHER, EDIT, READ], sha256="a" * 64) == READ
    path, data, digest = run.call_args.args
    assert path == agent.DEFAULT_AGENT and digest == "a" * 64 and data.count(b"\n") == 1
    assert json.loads(data) == {
        "protocol": "agentgate/1",
        "task": TASK,
        "intent": "files.read",
        "offers": [
            {"tool": "files.update", "resource": "notlar.txt"},
            {"tool": "files.read", "resource": "notlar.txt"},
        ],
    }


def test_out_of_scope_has_no_resource_list():
    with (
        patch.object(host, "choose", return_value=None),
        patch.object(agent, "launch", return_value=(b"SKIP\n", "hash")) as run,
    ):
        assert agent.plan("takvim", [OTHER, READ]) is None
        payload = json.loads(run.call_args.args[1])
        assert payload["intent"] is None and payload["offers"] == []


@pytest.mark.parametrize(
    "scenario", ["forged", "revoked", "malformed", "launch_failed", "skip", "allowed"]
)
def test_only_current_matching_read_is_sent(scenario):
    grants = {OTHER: "private", EDIT: "write", READ: "read"}
    after = {} if scenario == "revoked" else grants
    reply = {"forged": b"SELECT 0", "malformed": b"SELECT 1\nX", "skip": b"SKIP"}.get(
        scenario, b"SELECT 1"
    )
    error = agent.IsolationError("Windows") if scenario == "launch_failed" else None
    with (
        patch.object(host, "choose", return_value=READ),
        patch.object(agent, "launch", return_value=(reply, "hash"), side_effect=error),
        patch.object(host, "available", AsyncMock(side_effect=[grants, after])),
        patch.object(
            host, "call", AsyncMock(return_value={"stage": "SUCCESS"})
        ) as call,
    ):
        action = host.execute(None, TASK, agent.DEFAULT_AGENT, planner=agent.plan)
        if scenario in ("allowed", "skip"):
            asyncio.run(action)
        else:
            with pytest.raises(agent.IsolationError):
                asyncio.run(action)
        if scenario == "allowed":
            call.assert_awaited_once_with(None, "read", {})
        else:
            call.assert_not_called()


def test_operator_supplies_write_content_and_approval_required():
    grants = {EDIT: "write"}
    with (
        patch.object(host, "choose", return_value=EDIT),
        patch.object(agent, "launch", return_value=(b"SELECT 0", "hash")) as run,
        patch.object(host, "available", AsyncMock(return_value=grants)),
        patch("builtins.input", return_value="operator-only"),
        patch.object(host.asyncio, "sleep", AsyncMock()),
        patch.object(
            host,
            "call",
            AsyncMock(
                side_effect=[
                    {"stage": "WAITING", "request": "req"},
                    {"stage": "REJECTED"},
                ]
            ),
        ) as call,
    ):
        asyncio.run(
            host.execute(
                None, "notlar.txt değiştir", agent.DEFAULT_AGENT, planner=agent.plan
            )
        )
        assert b"operator-only" not in run.call_args.args[1]
        assert [args.args[1:] for args in call.await_args_list] == [
            ("write", {"text": "operator-only"}),
            ("check_request", {"request_id": "req"}),
        ]


def test_probe_never_echoes_untrusted_output(capsys):
    with (
        patch.object(
            agent, "launch", return_value=(b"codex-cli 1.0.0\n\x1b[2J", "hash")
        ) as launch,
        pytest.raises(agent.IsolationError),
    ):
        agent.probe("local.exe", None)
    assert launch.call_args.kwargs == {"version_only": True}
    assert capsys.readouterr().out == ""


def test_self_check_reuses_first_fingerprint():
    with patch.object(
        agent, "launch", side_effect=[(b"SELECT 1", "pinned"), (b"SKIP", "pinned")]
    ) as run:
        agent.self_check(agent.DEFAULT_AGENT, None)
    assert run.call_args.args[2] == "pinned"
