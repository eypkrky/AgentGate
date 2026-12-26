import sys
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from test_workspace import BASE
from test_workspace import env as env

from app.product import agent_watch as watch
from app.product.tenants import create_multi_tenant_app


def test_inventory_is_exact_grouped_and_same_session_only():
    names = watch.catalog("Helper.exe,claude.exe")
    assert "yerel yardımcım.exe" in watch.catalog("Yerel Yardımcım.exe")
    assert watch._counts(
        [
            SimpleNamespace(name=name, session=3)
            for name in ("agy.exe", "Antigravity.exe")
        ],
        3,
        names,
    ) == {"Antigravity": 2}
    with pytest.raises(ValueError):
        watch.catalog(",".join(f"test-{i}.exe" for i in range(65)))
    entries = [
        SimpleNamespace(name=name, session=session)
        for session, name in [
            (3, "Codex.EXE"),
            (3, "codex.exe"),
            (3, "Helper.EXE"),
            (3, None),
            (3, "codex-unknown.exe"),
            (3, "node.exe"),
            (3, "python.exe"),
            (3, "CLAUDE.exe"),
            (3, "not-codex.exe"),
            (2, "antigravity.exe"),
        ]
    ]
    assert watch._counts(entries, 3, names) == {
        "Codex": 2,
        "helper.exe": 1,
        "Claude": 1,
    }
    assert "helper.exe" not in watch.KNOWN


@pytest.mark.parametrize(
    "value", ["*", "../a.exe", "cmd.exe /x", "file", ".exe", "a.exe,", "a.exe," * 65]
)
def test_watch_rejects_invalid_settings(value):
    with pytest.raises(ValueError):
        watch.AgentWatch(value)


def test_inventory_recovers_without_false_exits_or_stale_results(monkeypatch):
    scan = Mock(
        side_effect=[
            {"Codex": 2},
            {"Codex": 1},
            OSError("private detail"),
            {"Codex": 1},
            {},
        ]
    )
    instance = watch.AgentWatch(scan=scan)
    assert instance.status()["status"] == "starting"
    instance.sample()
    first = instance.status()
    instance.sample()
    assert instance.status()["events"] == first["events"]
    assert instance.status()["active"][0]["processes"] == 1
    instance.sample()
    error = instance.status()
    assert error["status"] == "error" and not error["active"]
    assert "private" not in str(error)
    instance.sample()
    assert instance.status()["events"] == first["events"]
    assert instance.status()["active"][0]["since"] == first["active"][0]["since"]
    future = time.monotonic() + 100
    monkeypatch.setattr(watch.time, "monotonic", lambda: future)
    assert instance.status()["status"] == "stale" and not instance.status()["active"]
    instance.sample()
    assert instance.status()["status"] == "ok"
    assert [event["kind"] for event in instance.status()["events"]] == [
        "missing",
        "seen",
    ]
    instance.scan = Mock(side_effect=[{"Codex": 1}, {}] * 30)
    for _ in range(60):
        instance.sample()
    assert len(instance.status()["events"]) == 30


def test_discovery_checks_fixed_locations_without_running_launchers(tmp_path):
    for rel in [
        "AppData/Local/Programs/antigravity/antigravity.exe",
        "AppData/Roaming/npm/codex.cmd",
        ".local/bin/claude.exe",
        ".cargo/bin/unknown.exe",
        "some-project/cursor.exe",
    ]:
        path = tmp_path / rel
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text("invalid binary", encoding="utf-8")
    assert watch.installed_names(tmp_path) == {"Codex", "Claude", "Antigravity"}


def test_windows_aliases_group_sources_without_turning_desktop_into_code(tmp_path):
    for rel in [
        "AppData/Local/Microsoft/WindowsApps/chatgpt-classic.exe",
        "AppData/Local/Microsoft/WindowsApps/chatgpt-desktop.exe",
        "AppData/Local/Microsoft/WindowsApps/claude-desktop.exe",
        "AppData/Roaming/npm/claude.cmd",
        ".local/bin/claude.exe",
        "AppData/Local/Programs/antigravity/antigravity.exe",
        ".cargo/bin/agy.exe",
    ]:
        exe = tmp_path / rel
        exe.parent.mkdir(parents=True, exist_ok=True)
        exe.write_bytes(b"not executable")
    instance = watch.AgentWatch(
        scan=lambda _: {"ChatGPT": 2, "Claude Desktop": 1},
        discover=lambda: watch.installation_sources(tmp_path),
    )
    instance.sample()
    rows = {row["name"]: row for row in instance.status()["inventory"]}
    assert rows["Claude Desktop"]["client"] is None
    assert rows["Claude Desktop"]["sources"] == ["alias"]
    assert rows["Claude"]["sources"] == ["local", "npm"]
    assert rows["Claude"]["client"] == "claude" and rows["Claude"]["processes"] == 0
    assert rows["ChatGPT"]["sources"] == ["alias"]
    assert rows["Antigravity"]["sources"] == ["program", "cargo"]
    assert str(tmp_path) not in str(rows)
    assert watch._counts(
        [
            SimpleNamespace(name=n, session=5)
            for n in ("ChatGPT.exe", "chatgpt-desktop.exe", "claude-desktop.exe")
        ],
        5,
        watch.catalog(),
    ) == {"ChatGPT": 2, "Claude Desktop": 1}


def test_discovery_does_not_expose_paths_or_report_missing_on_error():
    instance = watch.AgentWatch(
        scan=lambda _: {},
        discover=Mock(
            side_effect=[
                {"Codex": ["npm", "private"], "private": ["private"]},
                OSError("private"),
            ]
        ),
    )
    instance.sample()
    status = instance.status()
    assert status["inventory"][0]["sources"] == ["npm"] and "private" not in str(status)
    instance.sample(refresh=True)
    status = instance.status()
    assert all(
        item["installed"] is None and not item["sources"]
        for item in status["inventory"]
    )
    assert status["discovered"] is None and "private" not in str(status)


def test_discovery_groups_installed_and_running_with_separate_freshness(monkeypatch):
    discover = Mock(
        side_effect=[{"Claude", "Codex", "ignored"}, {"Cursor"}, OSError("private")]
    )
    inventory = watch.AgentWatch(
        scan=Mock(side_effect=[{"Codex": 3}, {}, OSError(), {}]), discover=discover
    )
    inventory.sample()
    data = inventory.status()
    assert [row["client"] for row in data["inventory"]] == [
        "codex",
        "claude",
        "antigravity",
    ]
    assert data["inventory"][0]["processes"] == 3
    assert data["inventory"][1]["installed"] and not data["inventory"][2]["installed"]
    inventory.sample()
    assert discover.call_count == 1
    inventory.sample(refresh=True)
    assert inventory.status()["status"] == "error"
    row = inventory.status()["inventory"][0]
    assert (
        row["name"] == "Cursor" and row["client"] is None and row["processes"] is None
    )
    monkeypatch.setattr(watch, "DISCOVERY_INTERVAL", 0)
    inventory.sample()
    assert (
        inventory.status()["status"] == "ok"
        and inventory.status()["discovered"] is None
    )
    assert "private" not in str(inventory.status())


def test_passive_observation_is_fresh_bounded_and_scoped_to_session(monkeypatch):
    tick = Mock(return_value=100.0)
    monkeypatch.setattr(watch.time, "monotonic", tick)
    instance = watch.AgentWatch()
    instance.record("codex", "shell", "block", "before")
    assert instance.observe("a", "codex") == {
        "client": "codex",
        "status": "waiting",
        "seconds": 60,
    }
    assert instance.status("b")["observation"] is None
    instance.observe("b", "claude")
    assert not instance.record("codex", "shell", "block", "before")
    instance.record("claude", "file", "block", "other")
    assert instance.status("a")["observation"]["status"] == "waiting"
    assert instance.status("b")["observation"]["status"] == "received"
    tick.return_value = 159.9
    instance.record("codex", "request_action", "pass", "fresh")
    for i in range(31):
        instance.record("codex", "shell", "block", f"next-{i}")
    result = instance.status("a")["observation"]
    assert result["category"] == "request_action" and result["decision"] == "pass"
    assert "fresh" not in str(result)
    assert instance.observe("a", None) is None
    assert instance.status("a")["observation"] is None
    tick.return_value = 220
    assert instance.status("b")["observation"] is None
    for i in range(33):
        instance.observe(str(i), "codex")
    assert instance.status("0")["observation"] is None
    tick.return_value = 280
    instance.record("codex", "file", "block", "too-late")
    assert instance.status("32")["observation"] == {
        "client": "codex",
        "status": "timeout",
    }


def test_admin_loopback_and_lifespan(env, monkeypatch):
    path = "/v1/local-agents"
    monkeypatch.setenv("AGENTGATE_DESKTOP", "1")
    monkeypatch.setattr(watch, "INTERVAL", 0.05)

    def local(user=None):
        client = TestClient(env.app, base_url=BASE, client=("127.0.0.1", 44244))
        if user:
            client.cookies.update(user.cookies)
        return client

    assert local(env.admin).get(path).status_code == 404
    assert "agent_watch" not in local(env.admin).get("/v1/state").json()
    scan = Mock(return_value={"Codex": 1})
    env.app.state.agent_watch = watch.AgentWatch(scan=scan)
    assert local().get(path).status_code == 401
    assert env.admin.get(path).status_code == 404  # TestClient's non-loopback host
    for user in [
        env.staff,
        env.create("reviewer", "reviewer")[1],
        env.create("auditor", "auditor")[1],
    ]:
        assert local(user).get(path).status_code == 403
        assert "agent_watch" not in local(user).get("/v1/state").json()
    with pytest.raises(ValueError, match="Yerel ajan"):
        create_multi_tenant_app({"demo": env.app})
    with local(env.admin) as client:
        assert client.get("/v1/state").json()["agent_watch"]
        response = client.get(path)
        assert response.headers["cache-control"] == "no-store"
        assert response.json()["active"][0]["name"] == "Codex"
        scan.return_value = {}
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline and client.get(path).json()["active"]:
            time.sleep(0.03)
        assert client.get(path).json()["events"][0]["kind"] == "missing"
    calls = scan.call_count
    time.sleep(0.12)
    assert scan.call_count == calls


@pytest.mark.skipif(sys.platform != "win32", reason="Windows session only")
def test_windows_observes_own_executable_only_when_registered():
    name = Path(sys.executable).name.lower()
    assert name not in watch.KNOWN
    try:
        rows = watch.windows_snapshot({name: "test"})
    except OSError as exc:
        if str(exc) == "Interactive session required":
            pytest.skip("Non-interactive CI service")
        raise
    assert set(rows) == {"test"} and rows["test"] >= 1
