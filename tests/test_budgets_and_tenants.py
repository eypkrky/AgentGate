"""Tests for exact micro-USD budgets, provenance, legacy upgrades, and multi-tenant isolation."""

import hashlib
import json
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from test_firewall_policy import _grant, _req
from test_firewall_policy import fw_env as fw_env
from test_workspace import PASS
from test_workspace import env as env

from app.product import auth, store
from app.product.main import create_app
from app.product.source import Orders
from app.product.store import Job, Worker, connect
from app.product.tenants import (
    create_multi_tenant_app,
    create_tenant_app,
    list_tenants,
    provision_tenant,
    resolve_pg_url,
    safe_db_label,
    validate_slug,
)


def test_agent_token_and_usd_budget_enforcement(fw_env):
    e = fw_env
    gid = _grant(e, "files.read", "notlar.txt")

    assert e.staff.get("/v1/budgets").status_code == 403
    assert (
        e.staff.post(
            f"/v1/agents/{e.agent}/budget",
            json={"max_tokens_day": 100, "warn_pct": 60},
        ).status_code
        == 403
    )

    saved = e.admin.post(
        f"/v1/agents/{e.agent}/budget",
        json={"max_tokens_day": 100, "max_usd_day": 0.10, "warn_pct": 60},
    )
    assert saved.status_code == 200, saved.text

    # Client cannot self-certify verified usage.
    spoof = _req(
        e,
        "files.read",
        gid,
        usage={"tokens": 10, "cost_usd": 0.01, "source": "verified"},
    )
    assert spoof.status_code == 422

    # 1. Within budget (40 / 100 tokens, $0.04 / $0.10) -> MONITOR (tool base)
    r1 = _req(e, "files.read", gid, usage={"tokens": 40, "cost_usd": 0.04})
    assert r1.status_code == 200, r1.text
    assert r1.json()["code"] != "BUDGET_WARNING"

    # 2. Crosses warn_pct (80 / 100 tokens) -> BUDGET_WARNING (MONITOR)
    r2 = _req(e, "files.read", gid, usage={"tokens": 40, "cost_usd": 0.02})
    assert r2.status_code == 200, r2.text
    assert r2.json()["decision"] == "MONITOR"
    assert r2.json()["code"] == "BUDGET_WARNING"

    # 3. Exceeds daily token budget (120 > 100) -> BLOCKED (BUDGET_LIMIT)
    r3 = _req(e, "files.read", gid, usage={"tokens": 40, "cost_usd": 0.01})
    assert r3.status_code == 403
    assert r3.json()["code"] == "BUDGET_LIMIT"

    budgets = e.admin.get("/v1/budgets").json()["items"]
    mine = next(item for item in budgets if item["agent"] == e.agent)
    assert mine["used_tokens_24h"] == 80
    assert mine["used_micro_usd_24h"] == 60_000
    assert mine["unknown_cost_calls_24h"] == 0


def test_exact_micro_usd_boundary_and_independent_provenance(fw_env):
    e = fw_env
    gid = _grant(e, "files.read", "notlar.txt")

    saved = e.admin.post(
        f"/v1/agents/{e.agent}/budget",
        json={"max_tokens_day": 500, "max_usd_day": 0.30, "warn_pct": 99},
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["max_micro_usd_day"] == 300_000

    # 0.10 + 0.20 == exactly 0.30 MUST succeed (no float rounding false block).
    r1 = _req(e, "files.read", gid, usage={"tokens": 10, "cost_usd": 0.10})
    assert r1.status_code == 200, r1.text
    r2 = _req(e, "files.read", gid, usage={"tokens": 10, "cost_usd": 0.20})
    assert r2.status_code == 200, r2.text

    # +1 micro-USD MUST be blocked.
    r3 = _req(e, "files.read", gid, usage={"tokens": 1, "cost_usd": 0.000001})
    assert r3.status_code == 403
    assert r3.json()["code"] == "BUDGET_LIMIT"

    # Raise USD limit; token-only usage MUST still flag unknown cost.
    e.admin.post(
        f"/v1/agents/{e.agent}/budget",
        json={"max_tokens_day": 500, "max_usd_day": 1.00, "warn_pct": 90},
    )
    r_tok_only = _req(e, "files.read", gid, usage={"tokens": 15})
    assert r_tok_only.status_code == 200, r_tok_only.text
    assert r_tok_only.json()["code"] == "BUDGET_COST_UNKNOWN"

    # Cost-only usage MUST still estimate tokens independently.
    r_cost_only = _req(e, "files.read", gid, usage={"cost_usd": 0.05})
    assert r_cost_only.status_code == 200, r_cost_only.text
    budgets = e.admin.get("/v1/budgets").json()["items"]
    mine = next(item for item in budgets if item["agent"] == e.agent)
    assert mine["unknown_cost_calls_24h"] == 1
    assert mine["used_tokens_24h"] > 35


def test_legacy_0014_budget_upgrade_does_not_inflate_unknown_count(tmp_path):
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import text

    sessions = store.connect("sqlite:///" + (tmp_path / "legacy.db").as_posix())
    engine = sessions.kw["bind"]
    try:
        cfg = Config()
        cfg.set_main_option(
            "script_location", str(Path(store.__file__).parent / "migrations")
        )
        with engine.begin() as conn:
            cfg.attributes["connection"] = conn
            command.upgrade(cfg, "0014_budgets")
            t = store.now()
            conn.execute(
                text(
                    "INSERT INTO users (id,name,role,active) VALUES ('u1','owner','support',1)"
                )
            )
            conn.execute(
                text(
                    "INSERT INTO workers (id,name,owner,active,expiry,generation) "
                    "VALUES ('a1','LegacyAgent','u1',1,:exp,1)"
                ),
                {"exp": t + 3600},
            )
            conn.execute(
                text(
                    "INSERT INTO agent_budgets (agent,max_usd_day,warn_pct,updated) "
                    "VALUES ('a1',1.0,80,:t)"
                ),
                {"t": t},
            )
            conn.execute(
                text(
                    "INSERT INTO budget_usage (agent,job_id,tokens,cost_usd,created) "
                    "VALUES ('a1','j1',50,0.10,:t)"
                ),
                {"t": t},
            )
        store.migrate(engine)
        from app.product.budgets import usage_totals

        with sessions() as db:
            tokens, micro, unknown = usage_totals(db, "a1")
            assert tokens == 50
            assert micro == 100_000
            assert unknown == 0
    finally:
        engine.dispose()


def test_legacy_idempotency_signatures_replay_after_upgrade(fw_env):
    e = fw_env
    gid = _grant(e, "files.read", "notlar.txt")
    key = "legacy-idem-key-0001"
    usage = {"tokens": 25, "cost_usd": 0.05}

    def post_with_key(body_usage):
        return e.staff.post(
            "/v1/requests",
            headers={"Idempotency-Key": key},
            json={
                "agent": e.agent,
                "assignment": gid,
                "tool": "files.read",
                "usage": body_usage,
            },
        )

    first = post_with_key(usage)
    assert first.status_code == 200, first.text
    job_id = first.json()["id"]

    # Rewrite stored signature to 6881127 JSON format.
    legacy_payload = {
        "assignment": gid,
        "agent": e.agent,
        "tool": "files.read",
        "task": None,
        "usage": {"tokens": 25, "cost_usd": 0.05},
    }
    legacy_sig = hashlib.sha256(
        json.dumps(legacy_payload, separators=(",", ":")).encode()
    ).hexdigest()
    with e.sessions() as db:
        job = db.get(Job, job_id)
        job.signature = legacy_sig
        db.commit()

    replay = post_with_key(usage)
    assert replay.status_code == 200, replay.text
    assert replay.json()["replayed"] is True

    # Different usage amount MUST still be rejected with HTTP 409.
    conflict = post_with_key({"tokens": 26, "cost_usd": 0.05})
    assert conflict.status_code == 409


def test_ml_calibrate_endpoint(env):
    pytest.importorskip("sklearn")
    assert env.staff.post("/v1/ml/calibrate", json={"source": "synthetic"}).status_code == 403
    res = env.admin.post("/v1/ml/calibrate", json={"source": "synthetic"})
    assert res.status_code == 200, res.text
    body = res.json()
    assert 0.45 <= body["recommended"] <= 0.80
    assert body["train"] > 0 and body["test"] > 0
    assert len(body["points"]) == 8


def test_multi_tenant_workspace_isolation_collision_and_lifespan(tmp_path, monkeypatch):
    for bad in ("", "Default", "admin", "../escape", "a", "bad_slug", "foo--bar"):
        with pytest.raises(ValueError):
            validate_slug(bad)

    # Set a decoy global AGENTGATE_WORKSPACE_DIR; tenants MUST NOT inherit it.
    shared = tmp_path / "global_shared"
    shared.mkdir()
    (shared / "ornek.txt").write_text("GLOBAL LEAK", encoding="utf-8")
    monkeypatch.setenv("AGENTGATE_WORKSPACE_DIR", str(shared))

    t1 = provision_tenant(
        "acme-co", store="acme_store", admin_name="acmeadmin", password=PASS, root=tmp_path
    )
    t2 = provision_tenant(
        "beta-co", store="beta_store", admin_name="betaadmin", password=PASS, root=tmp_path
    )
    Path(t1["workspace_dir"], "ornek.txt").write_text("ACME SECRET", encoding="utf-8")
    Path(t2["workspace_dir"], "ornek.txt").write_text("BETA SECRET", encoding="utf-8")
    assert [t["slug"] for t in list_tenants(root=tmp_path)] == ["acme-co", "beta-co"]

    # Reject mounting two tenant apps sharing the same workspace directory.
    dup_a = create_app(connect(t1["db_url"]), Orders("acme_store", {}), workspace_dir=shared)
    dup_b = create_app(connect(t2["db_url"]), Orders("beta_store", {}), workspace_dir=shared)
    with pytest.raises(ValueError, match="çalışma dizinini"):
        create_multi_tenant_app({"acme-co": dup_a, "beta-co": dup_b})

    app_a = create_tenant_app(t1)
    app_b = create_tenant_app(t2)
    assert app_a.state.workspace_dir != app_b.state.workspace_dir
    assert "global_shared" not in app_a.state.workspace_dir

    # Verify parent lifespan runs startup sweep for BOTH tenants.
    calls = []
    from app.product import recovery

    orig_sweep = recovery.sweep

    def counting_sweep(*args, **kwargs):
        calls.append(1)
        return orig_sweep(*args, **kwargs)

    parent = create_multi_tenant_app({"acme-co": app_a, "beta-co": app_b})
    headers = {
        "Host": "127.0.0.1:8765",
        "Origin": "http://127.0.0.1:8765",
        "X-AgentGate": "1",
    }
    with patch.object(recovery, "sweep", side_effect=counting_sweep):
        with TestClient(parent) as client:
            assert len(calls) == 2
            auth.attempts.clear()
            assert client.post("/t/acme-co/v1/login", json={"name": "acmeadmin", "password": PASS}, headers=headers).status_code == 200
            assert client.post("/t/beta-co/v1/login", json={"name": "betaadmin", "password": PASS}, headers=headers).status_code == 200
            # Verify each tenant reads its own ornek.txt with different content.
            for slug, expected_text in (("acme-co", "ACME SECRET"), ("beta-co", "BETA SECRET")):
                prefix = f"/t/{slug}"
                sup = client.post(f"{prefix}/v1/users", json={"name": f"sup{slug[:2]}", "role": "support"}, headers=headers).json()
                with connect((t1 if slug == "acme-co" else t2)["db_url"])() as db:
                    worker = db.query(Worker).filter_by(owner=sup["id"]).first()
                assert worker is None
                sup_client = TestClient(parent)
                assert sup_client.post(f"{prefix}/v1/activate", json={"name": f"sup{slug[:2]}", "password": PASS, "token": sup["token"]}, headers=headers).status_code == 200
                assert sup_client.post(f"{prefix}/v1/login", json={"name": f"sup{slug[:2]}", "password": PASS}, headers=headers).status_code == 200
                agent_id = client.post(f"{prefix}/v1/agents", json={"name": "agent1", "owner": sup["id"]}, headers=headers).json()["id"]
                grant_id = client.post(f"{prefix}/v1/grants", json={"agent": agent_id, "tool": "files.read", "resource": "ornek.txt"}, headers=headers).json()["id"]
                read = sup_client.post(
                    f"{prefix}/v1/requests",
                    json={"agent": agent_id, "assignment": grant_id, "tool": "files.read"},
                    headers={**headers, "Idempotency-Key": f"tenant-read-{slug}-001"},
                )
                assert read.status_code == 200, read.text
                assert read.json()["result"]["text"] == expected_text


def test_pg_tenant_helpers_mask_userinfo_and_query_secrets(monkeypatch):
    raw = "postgresql+psycopg://postgres:SuperSecretPass@db:5432/agentgate?password=QueryLeak&sslpassword=AnotherLeak&options=-csearch_path%3Dtenant_alpha"
    monkeypatch.setenv("AGENTGATE_DB", raw)
    monkeypatch.delenv("AGENTGATE_POSTGRES_URL", raising=False)
    resolved = resolve_pg_url()
    assert resolved == raw
    masked = safe_db_label(resolved)
    assert "SuperSecretPass" not in masked
    assert "QueryLeak" not in masked
    assert "AnotherLeak" not in masked
    assert "***@db:5432/agentgate" in masked
    assert "schema=tenant_alpha" in masked

    with patch("psycopg.connect") as fake_connect:
        fake_conn = fake_connect.return_value.__enter__.return_value
        fake_conn.execute.return_value.fetchall.return_value = [
            ("tenant_alpha",),
            ("tenant_beta",),
        ]
        found = list_tenants()
        assert [t["slug"] for t in found] == ["alpha", "beta"]
        assert all("QueryLeak" not in t["display_target"] for t in found)
