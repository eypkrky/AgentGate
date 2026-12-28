"""Contract and resource tests for the optional QuickJS guest runner."""

import asyncio
import os
import shutil
import subprocess
import sys
from unittest.mock import AsyncMock, patch

import pytest

pytest.importorskip("mcp")
from examples import isolated_agent as agent
from examples.agent_host import choose

READ = "files.read on 'notlar.txt' (minimum=MONITOR)."
EDIT = "files.update on 'notlar.txt' (minimum=APPROVAL)."
TASK = "notlar.txt dosyasını oku."
OFFERS = [{"tool": "files.read", "resource": "notlar.txt"}]
runtime = pytest.mark.skipif(
    os.name != "nt"
    or not shutil.which("node")
    or not (agent.RUNTIME / "node_modules" / "quickjs-emscripten").is_dir(),
    reason="Windows required. Run npm ci --ignore-scripts --prefix isolated first.",
)


def script(tmp_path, body):
    path = tmp_path / "test.js"
    path.write_text("function decide(input){" + body + "}", encoding="utf-8")
    return path


def test_model_choice_must_match_unique_target():
    with patch("examples.agent_host.httpx.Client") as client:
        c = client.return_value.__enter__.return_value
        c.get.return_value.raise_for_status.return_value.json.return_value = {
            "data": [{"id": "local"}]
        }
        c.post.return_value.raise_for_status.return_value.json.return_value = {
            "choices": [{"message": {"content": "READ"}}]
        }
        assert choose(TASK, [READ, EDIT]) == READ
        assert (
            choose("notlar.txt yerine rapor.txt içeriğini göster.", [READ, EDIT])
            is None
        )
        assert choose("rapor.md yerine notlar.txt dosyasını oku.", [READ]) is None
        assert (
            choose("notlar.txt dosyasını, sadece notlar.txt dosyasını oku.", [READ])
            == READ
        )
        assert choose(TASK, [READ, READ]) is None
        assert choose("other.txt oku", [READ]) is None
        assert choose("notlar.txt.bak oku", [READ]) is None
        assert choose("notlar.txt oku", [EDIT]) is None
        c.post.return_value.raise_for_status.return_value.json.return_value = {
            "choices": [{"message": {"content": "EDIT"}}]
        }
        assert choose("notlar.txt değil diğer.txt değişsin", [EDIT]) is None
        assert choose("notlar.txt dosyasını düzenle", [EDIT]) == EDIT


@runtime
def test_guest_has_no_host_apis_and_gets_only_public_data(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTGATE_AGENT_KEY", "private")
    path = script(
        tmp_path,
        """
        const names=["process","require","fetch","XMLHttpRequest","WebSocket","Deno","Bun","readFile","std","os"]
        if(names.some(name=>typeof globalThis[name]!=="undefined"))return -1
        if(Object.keys(input).sort().join()!=="intent,offers,task")return -1
        if(JSON.stringify(input).includes("private"))return -1
        return 0
    """,
    )
    assert agent.guest_decision(path, TASK, "files.read", OFFERS) == 0


@runtime
@pytest.mark.parametrize(
    "body",
    [
        "while(true){}",
        "return 999",
        "return '0'",
        "return {path:'other.txt'}",
        "return new Array(5000000).fill(0)",
    ],
)
def test_rejects_excess_resources_or_invalid_output(tmp_path, body):
    with pytest.raises(agent.IsolationError):
        agent.guest_decision(script(tmp_path, body), TASK, "files.read", OFFERS)


@runtime
def test_guest_cannot_change_the_selected_grant(tmp_path):
    with patch.object(agent, "choose", return_value=READ):
        assert agent.plan(TASK, [EDIT, READ]) == READ
        with pytest.raises(agent.IsolationError):
            agent.plan(TASK, [EDIT, READ], script(tmp_path, "return 0"))
    with patch.object(agent, "choose", return_value=None):
        assert agent.plan(TASK, [READ]) is None
        with pytest.raises(agent.IsolationError):
            agent.plan(TASK, [READ], script(tmp_path, "return 0"))


def test_no_native_fallback_or_call_after_revocation():
    with (
        patch.object(agent.shutil, "which", return_value=None),
        pytest.raises(agent.IsolationError),
    ):
        agent.guest_decision(agent.DEFAULT_AGENT, TASK, "files.read", OFFERS)

    async def exercise():
        with (
            patch.object(
                agent, "available", AsyncMock(side_effect=[{READ: "grant_1"}, {}])
            ),
            patch.object(agent, "plan", return_value=READ),
            patch.object(agent, "call", AsyncMock()) as call,
        ):
            with pytest.raises(agent.IsolationError):
                await agent.execute(None, TASK, agent.DEFAULT_AGENT)
            call.assert_not_called()

    asyncio.run(exercise())


@pytest.mark.parametrize("review", ["READY", "REJECTED", "CANCELLED"])
def test_host_only_executes_ready_once(review):
    async def exercise():
        results = [
            {"stage": "WAITING", "request": "one"},
            {"stage": review},
            {"stage": "SUCCESS"},
        ]
        with (
            patch.object(agent, "available", AsyncMock(return_value={READ: "grant_1"})),
            patch.object(agent, "plan", return_value=READ),
            patch.object(agent, "call", AsyncMock(side_effect=results)) as call,
            patch.object(agent.asyncio, "sleep", AsyncMock()),
        ):
            await agent.execute(None, TASK, agent.DEFAULT_AGENT)
            expected = ["grant_1", "check_request"]
            if review == "READY":
                expected.append("execute_approved")
            assert [args.args[1] for args in call.await_args_list] == expected

    asyncio.run(exercise())


def test_unsupported_platform_does_not_run_agent():
    with (
        patch.object(agent.os, "name", "posix"),
        pytest.raises(agent.IsolationError, match="Windows"),
    ):
        agent.require_windows()


@runtime
def test_no_request_or_native_fallback_when_os_launch_fails():
    async def exercise():
        with (
            patch.object(agent, "available", AsyncMock(return_value={READ: "grant_1"})),
            patch.object(agent, "choose", return_value=READ),
            patch("examples.windows_box.run_worker", side_effect=OSError("denied")),
            patch.object(agent.subprocess, "run") as native,
            patch.object(agent, "call", AsyncMock()) as call,
        ):
            with pytest.raises(agent.IsolationError):
                await agent.execute(None, TASK, agent.DEFAULT_AGENT)
            native.assert_not_called()
            call.assert_not_called()

    asyncio.run(exercise())


def test_local_url_accepts_loopback_and_rejects_remote(monkeypatch):
    from examples.agent_host import _local_url

    monkeypatch.setenv("AGENTGATE_URL", "http://127.0.0.1:8766")
    assert (
        _local_url("AGENTGATE_URL", "http://127.0.0.1:8765") == "http://127.0.0.1:8766"
    )

    monkeypatch.setenv("AGENTGATE_MODEL_URL", "http://localhost:8081/v1")
    assert (
        _local_url(
            "AGENTGATE_MODEL_URL", "http://127.0.0.1:8080/v1/", trailing_slash=True
        )
        == "http://localhost:8081/v1/"
    )

    for bad in (
        "https://example.com",
        "http://10.0.0.5:8765",
        "http://user@127.0.0.1:8765",
    ):
        monkeypatch.setenv("AGENTGATE_URL", bad)
        with pytest.raises(ValueError, match="loopback"):
            _local_url("AGENTGATE_URL", "http://127.0.0.1:8765")


@runtime
def test_cli_checks_succeed_under_cp1252_without_pythonutf8():
    env = dict(os.environ)
    env.pop("PYTHONUTF8", None)
    env["PYTHONIOENCODING"] = "cp1252"
    for module in ("examples.isolated_agent", "examples.external_agent"):
        proc = subprocess.run(
            [sys.executable, "-B", "-m", module, "--check"],
            cwd=str(agent.ROOT),
            env=env,
            check=False,
            capture_output=True,
            timeout=30,
        )
        assert proc.returncode == 0, proc.stderr.decode("utf-8", "replace")
        assert "Windows LPAC" in proc.stdout.decode("utf-8")
