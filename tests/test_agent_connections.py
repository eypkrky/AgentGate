import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_workspace import BASE
from test_workspace import env as env

from app.product import agent_connections as links
from app.product import guard_hook, guard_setup
from app.product.agent_watch import AgentWatch
from app.product.store import Event


@pytest.fixture
def panel(tmp_path):
    root = tmp_path.resolve()
    script = root / "app/product/guard_hook.py"
    script.parent.mkdir(parents=True)
    script.touch()
    script.with_name("guard.cmd").touch()
    python = root / ".venv/Scripts/python.exe"
    python.parent.mkdir(parents=True)
    python.touch()
    project = root / "örnek proje"
    project.mkdir()
    targets = {
        client: root / "profile" / client / "settings.json"
        for client in guard_hook.CLIENTS
    }
    return links.Connections(
        root / ".local/guard.key",
        script=script,
        targets=targets,
        choose=lambda: project,
    )


@pytest.mark.parametrize("client", guard_hook.CLIENTS)
def test_connections_exact_actions_and_pairing(panel, client):
    target = panel.targets[client]

    def inspect():
        return panel.status("a", "user")["clients"][client]

    assert inspect() == "absent"
    first = panel.preview("a", "user", client, "install")
    assert not target.exists() and not panel.key.exists()
    with pytest.raises(links.ConnectionIssue):
        panel.apply("other", first["token"])
    result = panel.apply("a", first["token"])
    assert result == {"client": client, "scope": "user", "action": "install"}
    assert target.read_text(encoding="utf8") == first["definition"]
    assert inspect() == "ready"
    with pytest.raises(links.ConnectionIssue):
        panel.apply("a", first["token"])
    panel.key.unlink()
    assert inspect() == "unpaired"
    panel.apply("a", panel.preview("a", "user", client, "pair")["token"])
    assert inspect() == "ready"
    key = panel.key.read_bytes()
    panel.apply("a", panel.preview("a", "user", client, "remove")["token"])
    assert not target.exists() and panel.key.read_bytes() == key


def test_existing_data_never_overwritten_or_exposed(panel):
    p = panel.targets["codex"]
    token = panel.preview("a", "user", "codex", "install")["token"]
    p.parent.mkdir(parents=True)
    p.write_text("private content", encoding="utf-8")
    with pytest.raises(links.ConnectionIssue):
        panel.apply("a", token)
    info = panel.status("a", "user")
    assert info["clients"]["codex"] == "conflict"
    assert "private" not in str(info) and not panel.key.exists()
    proposal = panel.preview("a", "user", "codex", "show")
    assert "token" not in proposal and "private content" not in str(proposal)
    assert "PreToolUse" in proposal["definition"]
    for action in ("install", "remove", "pair"):
        with pytest.raises(links.ConnectionIssue):
            panel.preview("a", "user", "codex", action)
    assert p.read_bytes() == b"private content"


def test_project_is_session_bound_and_previews_expire(panel, monkeypatch):
    scope = panel.select("alice")
    assert scope == panel.select("alice") and len(scope) == 32
    assert not panel.status("bob", "user")["projects"]
    assert panel.status("alice", scope)["projects"] == [
        {"id": scope, "name": "örnek proje"}
    ]
    with pytest.raises(links.ConnectionIssue):
        panel.preview("bob", scope, "codex", "install")
    monkeypatch.setattr(links, "PREVIEW_SECONDS", 0)
    token = panel.preview("alice", scope, "codex", "install")["token"]
    with pytest.raises(links.ConnectionIssue, match="süresi"):
        panel.apply("alice", token)
    monkeypatch.setattr(links, "PREVIEW_SECONDS", 120)
    panel.apply("alice", panel.preview("alice", scope, "codex", "install")["token"])
    dest = panel.choose() / guard_setup.PROJECTS["codex"]
    assert dest.is_file() and not panel.targets["codex"].exists()
    token = panel.preview("alice", scope, "codex", "remove")["token"]
    dest.write_bytes(b"changed")
    with pytest.raises(links.ConnectionIssue):
        panel.apply("alice", token)
    assert dest.read_bytes() == b"changed"


def test_scope_overview_is_session_bound_and_refreshes_each_project(panel):
    first = panel.select("a")
    root = panel.choose()
    second_root = root.parent / "diğer" / root.name
    second_root.mkdir(parents=True)
    panel.choose = lambda: second_root
    second = panel.select("a")
    for key, client in [("user", "claude"), (first, "codex"), (second, "antigravity")]:
        token = panel.preview("a", key, client, "install")["token"]
        panel.apply("a", token)

    data = panel.status("a", second)
    overview = data["overview"]
    assert list(overview) == ["user", first, second]
    assert overview["user"]["claude"] == overview[first]["codex"] == "ready"
    assert overview[second] == data["clients"]
    assert data["actions"]["codex"] == ["install"]
    assert "remove" in data["actions"]["antigravity"]
    assert len({row["name"] for row in data["projects"]}) == 2
    assert str(root.parent) not in str(data)
    other = panel.status("b", "user")
    assert other["overview"] == {"user": overview["user"]}
    assert first not in str(other) and second not in str(other)
    dest = root / guard_setup.PROJECTS["codex"]
    dest.write_bytes(b"private contents")
    changed = panel.status("a", second)
    assert changed["overview"][first]["codex"] == "conflict"
    assert "private contents" not in str(changed)
    root.rename(root.with_name("moved"))
    moved = panel.status("a", "user")
    assert set(moved["overview"][first].values()) == {"unavailable"}
    assert moved["overview"][second]["antigravity"] == "ready"


@pytest.mark.parametrize("client", guard_hook.CLIENTS)
def test_overlap_preview_rechecks_related_scopes_and_does_not_cross_sessions(
    panel, client
):
    scope = panel.select("a")
    first = panel.preview("a", scope, client, "install")
    assert not first["overlaps"] and first["creates_key"]
    panel.apply("a", first["token"])
    assert not panel.preview("b", "user", client, "install")["overlaps"]
    preview = panel.preview("a", "user", client, "install")
    assert preview["overlaps"] == [scope] and not preview["creates_key"]
    dest = panel.choose() / guard_setup.PROJECTS[client]
    dest.unlink()
    with pytest.raises(links.ConnectionIssue, match="kapsam"):
        panel.apply("a", preview["token"])
    assert not panel.targets[client].exists()
    token = panel.preview("a", "user", client, "install")["token"]
    dest.write_bytes(first["definition"].encode())
    with pytest.raises(links.ConnectionIssue, match="kapsam"):
        panel.apply("a", token)
    assert not panel.targets[client].exists()
    panel.apply("a", panel.preview("a", "user", client, "install")["token"])
    panel.key.unlink()
    pair = panel.preview("a", scope, client, "pair")
    assert pair["overlaps"] == ["user"] and pair["creates_key"]
    panel.apply("a", pair["token"])
    remove = panel.preview("a", scope, client, "remove")
    assert not remove["overlaps"] and not remove["creates_key"]
    panel.apply("a", remove["token"])
    assert panel.targets[client].is_file()
    assert panel.preview("a", scope, client, "install")["overlaps"] == ["user"]


def test_separate_projects_do_not_overlap(panel):
    first = panel.select("a")
    panel.apply("a", panel.preview("a", first, "codex", "install")["token"])
    other = panel.choose().parent / "other"
    other.mkdir()
    panel.choose = lambda: other
    second = panel.select("a")
    assert not panel.preview("a", second, "codex", "install")["overlaps"]
    assert not panel.preview("a", "user", "claude", "install")["overlaps"]


def test_hardlinks_and_broken_keys_do_not_get_replaced(panel):
    dest = panel.targets["claude"]
    dest.parent.mkdir(parents=True)
    source = dest.parent / "protected"
    source.write_bytes(b"existing")
    os.link(source, dest)
    assert panel.status("a", "user")["clients"]["claude"] == "unavailable"
    panel.key.parent.mkdir()
    panel.key.write_bytes(b"bad")
    assert panel.status("a", "user")["clients"]["codex"] == "invalid_key"
    with pytest.raises(links.ConnectionIssue):
        panel.preview("a", "user", "codex", "install")
    assert panel.key.read_bytes() == b"bad"


def test_folder_choice_can_be_cancelled_and_rejects_unsafe_targets(panel, monkeypatch):
    panel.choose = lambda: ""
    assert panel.select("a") is None
    for item in [Path("relative"), Path("../tmp"), Path(panel.key.anchor)]:
        panel.choose = lambda chosen=item: chosen
        with pytest.raises(links.ConnectionIssue):
            panel.select("a")
    assert panel.status("a", "user")["projects"] == []


URL = "/v1/local-agents"


def local(env, user):
    client = TestClient(
        env.app,
        base_url=BASE,
        client=("127.0.0.1", 41817),
        headers={"X-AgentGate": "1"},
    )
    if user:
        client.cookies.update(user.cookies)
    return client


def connect(env, panel):
    env.app.state.agent_watch = AgentWatch(
        scan=lambda _: {"Codex": 2}, key_path=panel.key, discover=lambda: {"Claude"}
    )
    env.app.state.agent_connections = panel
    return local(env, env.admin)


def test_connection_routes_must_be_local_human_admin(env, panel):
    client = local(env, env.admin)
    assert client.post(URL + "/project", json={}).status_code == 404
    connect(env, panel)
    for c, code in [
        (local(env, None), 401),
        (env.admin, 404),
        (local(env, env.staff), 403),
        (local(env, env.create("audit", "auditor")[1]), 403),
        (local(env, env.create("review", "reviewer")[1]), 403),
    ]:
        for path, data in [
            ("project", {}),
            ("scan", {}),
            ("observe", {"client": "codex"}),
            ("preview", dict(scope="user", client="codex", action="install")),
            ("apply", dict(token="a" * 32, confirmed=True)),
        ]:
            assert c.post(URL + "/" + path, json=data).status_code == code
    assert (
        client.post(
            URL + "/project", json={}, headers={"Origin": "https://other.invalid"}
        ).status_code
        == 403
    )
    assert not panel._projects and not panel.key.exists()
    env.app.state.secure = True
    try:
        assert client.post(URL + "/project", json={}).status_code == 404
    finally:
        env.app.state.secure = False


def test_observation_accepts_only_new_authenticated_checks(env, panel):
    client = connect(env, panel)
    url = URL + "/observe"
    for invalid in [
        {},
        {"client": "other"},
        {"client": "codex", "path": "not allowed"},
    ]:
        assert client.post(url, json=invalid).status_code == 422
    response = client.post(url, json={"client": "codex"})
    assert (
        response.status_code == 200
        and response.json()["observation"]["status"] == "waiting"
    )
    assert not panel.key.exists() and not any(
        p.exists() for p in panel.targets.values()
    )
    guard_setup.pair(panel.key)
    nonce = "c" * 32
    data = {"client": "codex", "category": "file", "nonce": nonce}
    hook = local(env, None)
    assert hook.post(URL + "/check", json=data).status_code == 403
    assert client.get(URL).json()["observation"]["status"] == "waiting"
    proof = guard_hook.signature(
        panel.key.read_bytes(), "request", "codex", "file", nonce
    )
    assert (
        hook.post(URL + "/check", json=data, headers={"X-Guard": proof}).status_code
        == 200
    )
    result = client.get(URL).json()["observation"]
    assert result["status"] == "received" and result["decision"] == "block"
    assert set(result) == {"client", "time", "status", "decision", "category"}
    assert client.post(url, json={"client": None}).json() == {"observation": None}
    assert client.get(URL).json()["observation"] is None


def test_preview_apply_changes_only_the_chosen_project_and_audits(env, panel):
    client = connect(env, panel)
    data = client.post(URL + "/scan", json={}).json()
    assert data["inventory"][0]["processes"] == 2
    assert data["connections"]["clients"]["codex"] == "absent"
    assert data["connections"]["scope"] == "user"
    scope = client.post(URL + "/project", json={}).json()["scope"]
    dest = panel.choose() / guard_setup.PROJECTS["codex"]
    for action, state in [("install", "ready"), ("remove", "absent")]:
        preview = client.post(
            URL + "/preview", json=dict(client="codex", scope=scope, action=action)
        )
        assert (
            preview.status_code == 200
            and preview.headers["cache-control"] == "no-store"
        )
        assert preview.json()["target"] == str(dest)
        token = preview.json()["token"]
        assert (
            client.post(
                URL + "/apply", json={"token": token, "confirmed": False}
            ).status_code
            == 422
        )
        assert (
            client.post(
                URL + "/apply", json={"token": token, "confirmed": True}
            ).status_code
            == 200
        )
        assert (
            client.post(
                URL + "/apply", json={"token": token, "confirmed": True}
            ).status_code
            == 409
        )
        status = client.get(URL, params={"scope": scope}).json()
        assert status["connections"]["clients"]["codex"] == state
        assert (
            client.get(URL).json()["connections"]["overview"][scope]["codex"] == state
        )
        assert dest.exists() == (state == "ready")
        assert client.get(URL).json()["connections"]["clients"]["codex"] == "absent"
        assert not status["decisions"] and panel.key.read_bytes().hex() not in str(
            status
        )
        assert str(panel.choose().parent) not in str(status)
    with env.sessions() as db:
        rows = (
            db.query(Event).filter_by(kind="LOCAL_CONNECTION").order_by(Event.id).all()
        )
        assert [e.detail for e in rows] == [
            {"action": a, "scope": "project"} for a in ("install", "remove")
        ]
        assert all(e.ref == "codex" for e in rows)


def test_panel_does_not_accept_paths_or_commands_from_browser(env, panel):
    client = connect(env, panel)
    good = dict(client="codex", scope="user", action="install")
    for fields in [
        {"scope": "C:/Users/Public"},
        {"scope": "f" * 32},
        {"client": "other"},
        {"action": "write"},
        {"path": "settings.json"},
        {"script": "arbitrary"},
    ]:
        assert client.post(URL + "/preview", json={**good, **fields}).status_code in (
            409,
            422,
        )
    assert not panel.key.exists() and not panel.targets["codex"].exists()
    panel.choose = lambda: ""
    assert client.post(URL + "/project", json={}).json() == {"scope": None}


def test_project_cannot_disguise_profile_target(panel):
    panel.targets["codex"] = panel.choose() / guard_setup.PROJECTS["codex"]
    scope = panel.select("a")
    assert panel.status("a", scope)["clients"]["codex"] == "unavailable"
    with pytest.raises(links.ConnectionIssue):
        panel.preview("a", scope, "codex", "install")


@pytest.mark.parametrize("problem", ["invalid_key", "missing_runtime"])
def test_can_remove_only_our_definition_when_unhealthy(panel, problem):
    panel.apply("a", panel.preview("a", "user", "codex", "install")["token"])
    if problem == "invalid_key":
        panel.key.write_bytes(b"bad")
    else:
        panel.script.with_name("guard.cmd").unlink()
    status = panel.status("a", "user")
    assert status["clients"]["codex"] == problem
    assert "remove" in status["actions"]["codex"]
    assert "remove" not in status["actions"]["antigravity"]
    panel.apply("a", panel.preview("a", "user", "codex", "remove")["token"])
    assert not panel.targets["codex"].exists()


def test_distinguish_duplicate_project_names(panel):
    first = panel.select("a")
    root = panel.choose()
    sibling = root.parent / "other" / root.name
    sibling.mkdir(parents=True)
    panel.choose = lambda: sibling
    second = panel.select("a")
    projects = panel.status("a", second)["projects"]
    assert projects[0]["name"] != projects[1]["name"]
    assert projects[0]["id"] == first and projects[1]["id"] == second
    assert str(root.parent) not in str(projects)


def test_native_picker_timeout_releases_lock_and_never_accepts_a_path_from_http(
    panel, monkeypatch
):
    from subprocess import CompletedProcess, TimeoutExpired
    from unittest.mock import Mock

    chosen = panel.choose()
    run = Mock(
        side_effect=[
            TimeoutExpired("private", 120),
            CompletedProcess("pick", 0, str(chosen).encode()),
        ]
    )
    monkeypatch.setattr(links.subprocess, "run", run)
    monkeypatch.setattr(links.subprocess, "CREATE_NO_WINDOW", 0, raising=False)
    panel.choose = links.choose_folder
    with pytest.raises(links.ConnectionIssue, match="zaman aşımına"):
        panel.select("a")
    token = panel.select("a")
    assert panel.status("a", token)["projects"][0]["name"] == chosen.name
    call = run.call_args
    assert call.kwargs["timeout"] == 120 and call.kwargs["check"]
    assert str(chosen) not in str(call.args)
    assert call.args[0][1:5] == ["-I", "-S", "-B", "-c"]
    compile(call.args[0][-1], "<test>", "exec")


def test_confirmed_change_reports_audit_failure(env, panel, monkeypatch):
    from app.product import operations
    from sqlalchemy.exc import SQLAlchemyError

    client = connect(env, panel)
    token = client.post(
        URL + "/preview", json=dict(client="claude", scope="user", action="install")
    ).json()["token"]

    def fail(*args, **kw):
        raise SQLAlchemyError("private")

    monkeypatch.setattr(operations, "audit", fail)
    res = client.post(URL + "/apply", json=dict(token=token, confirmed=True))
    assert res.status_code == 200 and res.json()["audit_saved"] is False
    assert "private" not in res.text and panel.targets["claude"].is_file()
    assert client.get(URL).json()["connections"]["clients"]["claude"] == "ready"
