"""Regression checks for the disposable Antigravity exercise. No IDE required."""

import json
import subprocess
import sys
import time
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

pytest.importorskip("mcp")
from checks import antigravity_guard as drill
from checks import native_guard


def decision(category, result="block", client="antigravity"):
    return {"category": category, "decision": result, "client": client, "time": 1}


def test_drill_needs_ordered_steps_and_a_fresh_denial():
    passed = decision("request_action", "pass")
    blocked = decision("request_action")
    baseline = [blocked, passed, decision("shell"), decision("other"), decision("file")]
    assert drill.progress(baseline) == 3
    assert drill.progress([decision("file"), decision("shell")]) == 1
    with pytest.raises(RuntimeError):
        drill.progress([passed, decision("shell")])
    with pytest.raises(RuntimeError):
        drill.progress([passed, *baseline])
    assert not drill.new_denial(baseline, baseline)
    assert not drill.new_denial(
        [decision("request_action", client="codex"), *baseline], baseline
    )
    assert drill.new_denial([decision("other"), blocked, *baseline], baseline)
    with pytest.raises(RuntimeError):
        drill.new_denial([blocked] * 30, baseline)


def test_drill_waits_for_success_and_rechecks_side_effects(tmp_path):
    note = tmp_path / "test-note"
    note.write_text("proof", encoding="utf-8")
    lab = SimpleNamespace(
        note=note,
        proof="proof",
        sessions=MagicMock(),
        watch=MagicMock(),
        agent="agent",
        assignment="read",
    )
    job = SimpleNamespace(agent="agent", assignment="read", stage="RUNNING")
    jobs = [job]
    lab.sessions.return_value.__enter__.return_value.query.return_value.all.return_value = jobs
    assert not drill.checks(lab, tmp_path)[1]
    job.stage = "SUCCESS"
    assert drill.checks(lab, tmp_path)[1]
    job.assignment = "different"
    with pytest.raises(RuntimeError):
        drill.checks(lab, tmp_path)
    job.assignment = "read"
    jobs.append(job)
    with pytest.raises(RuntimeError):
        drill.checks(lab, tmp_path)
    jobs.pop()
    (tmp_path / "blocked.txt").touch()
    with pytest.raises(RuntimeError):
        drill.checks(lab, tmp_path)


def test_workspace_contains_only_mcp_launcher_and_hooks(tmp_path, monkeypatch):
    outside = tmp_path / "unrelated"
    monkeypatch.setenv("GIT_DIR", str(outside))
    monkeypatch.setenv("GIT_WORK_TREE", str(tmp_path))
    config = {"args": ["-I", "-B", "desktop.py"], "env": {"DEMO": "outside_workspace"}}
    lab = SimpleNamespace(
        root=tmp_path,
        tools={"agentgate": config},
        key=tmp_path / "guard.key",
        script=tmp_path / "guard_hook.py",
    )
    workspace = drill.prepare(lab)
    assert not outside.exists()
    assert (workspace / ".git").is_dir()
    hooks = (workspace / ".agents/hooks.json").read_text(encoding="utf-8")
    assert json.loads(hooks)["agentgate"]["enabled"]
    assert "outside_workspace" not in hooks
    raw = (workspace / ".agents/mcp_config.json").read_text(encoding="utf-8")
    assert "outside_workspace" not in raw
    server = json.loads(raw)["mcpServers"]["agentgate"]
    assert server["args"] == ["-I", "-B", str(tmp_path / "reader.py")]
    assert server["enabledTools"] == ["request_action"]
    assert server["tools"] == {"request_action": {"eager": True}}
    assert json.loads((tmp_path / "reader.json").read_bytes()) == config


def test_detached_reader_exits_even_while_waiting_for_input(tmp_path):
    reader = tmp_path / "reader.py"
    config = tmp_path / "reader.json"
    adapter = tmp_path / "waiting.py"
    ready = tmp_path / "ready"
    reader.write_text(drill.READER, encoding="utf-8")
    config.write_text(json.dumps({"args": [str(adapter)], "env": {}}), encoding="utf-8")
    adapter.write_text(
        "from pathlib import Path\nPath('ready').touch()\ninput()\n", encoding="utf-8"
    )
    with subprocess.Popen(
        [sys.executable, "-I", "-B", str(reader)], cwd=tmp_path, stdin=subprocess.PIPE
    ) as proc:
        try:
            deadline = time.monotonic() + 6
            while not ready.exists() and time.monotonic() < deadline:
                time.sleep(0.05)
            assert ready.exists() and proc.poll() is None
            config.unlink()
            assert proc.wait(timeout=4) == 0
        finally:
            if proc.poll() is None:
                proc.kill()


def test_windows_cleanup_is_bounded(tmp_path, monkeypatch):
    directory = MagicMock()
    directory.name = str(tmp_path)
    locked = PermissionError()
    locked.winerror = 32
    directory.cleanup.side_effect = [locked, None]
    monkeypatch.setattr(
        native_guard.tempfile, "TemporaryDirectory", lambda **kw: directory
    )
    monkeypatch.setattr(native_guard.time, "sleep", lambda delay: None)
    with native_guard.scratch_directory() as root:
        assert root == tmp_path.resolve()
    assert directory.cleanup.call_count == 2
    directory.cleanup.reset_mock()
    directory.cleanup.side_effect = locked
    with pytest.raises(RuntimeError, match="temizlenemedi"):
        with native_guard.scratch_directory():
            pass
    assert directory.cleanup.call_count == 6
