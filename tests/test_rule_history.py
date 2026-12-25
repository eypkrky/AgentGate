from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import pytest
from test_firewall_policy import _grant, _req
from test_firewall_policy import fw_env as fw_env
from test_workspace import env as env

from app.product.store import Event, Job

ROOT = "/v1/firewall/"
HISTORY = ROOT + "history"


def rules(e):
    return e.admin.get(ROOT + "export").json()["rules"]


def log(e):
    return e.admin.get(HISTORY).json()["items"]


def add(e, name="Test rule", **fields):
    result = e.admin.post(
        ROOT + "rules", json={"name": name, "action": "BLOCK", **fields}
    )
    assert result.status_code == 200, result.text
    return ROOT + "rules/" + result.json()["id"]


def restore(e, target, current):
    return e.admin.post(f"{HISTORY}/{target}/restore", json={"current": current})


def test_admin_only_exact_rollback_and_redo(env):
    e = env
    assert log(e)[0]["operation"] == "BASE"
    url = add(e, agent_id=e.agent, priority=27, dlp_mode="BLOCK", tainted_only=True)
    saved = rules(e)
    for client in [e.staff, e.create("reviewtwo", "reviewer")[1]]:
        assert client.get(HISTORY).status_code == 403
        assert client.get(HISTORY + "/1").status_code == 403
        assert (
            client.post(HISTORY + "/1/restore", json={"current": 2}).status_code == 403
        )
    assert e.admin.post(url + "/toggle", json={"enabled": False}).status_code == 200
    assert e.admin.post(url + "/delete", json={}).status_code == 200
    assert (
        e.admin.post(
            ROOT + "import",
            json={
                "schema": "agentgate.firewall.v1",
                "mode": "replace",
                "rules": [{"name": "Other", "action": "MONITOR"}],
            },
        ).status_code
        == 200
    )
    after = rules(e)
    assert [r["operation"] for r in log(e)] == [
        "IMPORT",
        "DELETE",
        "TOGGLE",
        "CREATE",
        "BASE",
    ]
    preview = e.admin.get(HISTORY + "/2").json()
    assert preview["current"] == 5 and len(preview["changes"]) == 2
    assert restore(e, 2, 4).status_code == 409
    assert restore(e, 2, 5).json()["version"] == 6
    assert rules(e) == saved
    assert restore(e, 2, 6).status_code == 409
    assert restore(e, 5, 6).status_code == 200 and rules(e) == after
    assert restore(e, 1, 7).status_code == 200 and rules(e) == []
    assert len(log(e)) == 8 and log(e)[0]["source"] == 1
    with e.sessions() as db:
        assert db.query(Event).filter_by(kind="FIREWALL_REVISION").count() == 7


def test_rollback_cancels_affected_jobs_and_only_one_can_win(fw_env):
    e = fw_env
    path = add(e, tool_pattern="files.update", resource_pattern="notlar.txt")
    assert e.admin.post(path + "/toggle", json={"enabled": False}).status_code == 200
    gid = _grant(e, "files.update", "notlar.txt")
    job = _req(e, "files.update", gid, arguments={"text": "review me"}).json()["id"]
    add(e, "Unrelated", tool_pattern="files.create")
    with e.sessions() as db:
        assert db.get(Job, job).stage == "WAITING"
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda _: restore(e, 2, 4), range(2)))
    assert sorted(r.status_code for r in outcomes) == [200, 409]
    with e.sessions() as db:
        assert db.get(Job, job).stage == "CANCELLED"
    assert len(log(e)) == 5
    assert (
        _req(e, "files.update", gid, arguments={"text": "review me"}).status_code == 403
    )


def test_no_partial_change_on_failure_and_paged_history(env):
    e = env
    add(e)
    with patch(
        "app.product.rule_history.audit", side_effect=RuntimeError("interrupted")
    ):
        with pytest.raises(RuntimeError):
            restore(e, 1, 2)
    assert len(log(e)) == 2 and len(rules(e)) == 1
    for i in range(20):
        add(e, "Extra " + str(i))
    first = e.admin.get(HISTORY).json()
    last = e.admin.get(HISTORY + "?before=" + str(first["next"])).json()
    assert [x["version"] for x in first["items"] + last["items"]] == list(
        range(22, 0, -1)
    )
    assert last["next"] is None


def test_upgrade_snapshots_existing_rules(tmp_path):
    from pathlib import Path

    from alembic import command
    from alembic.config import Config

    from app.product import store

    sessions = store.connect("sqlite:///" + (tmp_path / "preexisting.db").as_posix())
    engine = sessions.kw["bind"]
    try:
        cfg = Config()
        cfg.set_main_option(
            "script_location", str(Path(store.__file__).parent / "migrations")
        )
        with engine.begin() as conn:
            cfg.attributes["connection"] = conn
            command.upgrade(cfg, "0011_firewall")
            conn.execute(
                store.FirewallRule.__table__.insert().values(
                    name="Legacy", action="BLOCK", agent_id="a" * 32
                )
            )
        store.migrate(engine)
        store.migrate(engine)
        with sessions() as db:
            first = db.query(store.FirewallRevision).one()
            assert first.version == 1 and first.rules[0]["name"] == "Legacy"
            assert first.rules[0]["agent_id"] == "a" * 32
    finally:
        engine.dispose()


def test_reimporting_identical_settings_does_not_break_rollback(env):
    e = env
    add(e)
    bundle = e.admin.get(ROOT + "export").json()
    assert (
        e.admin.post(ROOT + "import", json={**bundle, "mode": "replace"}).status_code
        == 200
    )
    assert len(log(e)) == 2
    assert restore(e, 1, 2).status_code == 200
    assert rules(e) == []


def test_postgres_runtime_role_covers_all_tables():
    from app.product import container, store

    statements = []

    class FakeConnection:
        def execute(self, statement):
            statements.append(str(statement))
            return self

        def fetchone(self):
            return (1,)

    container.provision(FakeConnection(), "x" * 32)
    insert_update = [
        stmt
        for stmt in statements
        if stmt.startswith(("GRANT INSERT ", "GRANT INSERT, UPDATE", "GRANT UPDATE "))
    ]
    granted = set()
    for stmt in insert_update:
        tables_part = stmt.split(" ON ", 1)[1].split(" TO ", 1)[0]
        granted.update(t.strip() for t in tables_part.split(","))
    assert "firewall_revisions" in granted
    missing = set(store.Base.metadata.tables) - granted
    assert not missing, f"Missing runtime grants for tables: {sorted(missing)}"
