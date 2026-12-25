"""Tests for exact micro-USD budgets, provenance, ML calibration, and multi-tenant isolation."""

from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from test_firewall_policy import _grant, _req
from test_firewall_policy import fw_env as fw_env
from test_workspace import PASS
from test_workspace import env as env

from app.product import auth
from app.product.main import create_app
from app.product.source import Orders
from app.product.store import connect
from app.product.tenants import (
    create_multi_tenant_app,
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

    # 1. Within budget (40 / 100 tokens, $0.04 / $0.10) -> MONITOR (tool base)
    r1 = _req(e, "files.read", gid, usage={"tokens": 40, "cost_usd": 0.04, "source": "verified"})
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


def test_exact_micro_usd_boundary_and_unknown_cost_provenance(fw_env):
    e = fw_env
    gid = _grant(e, "files.read", "notlar.txt")

    saved = e.admin.post(
        f"/v1/agents/{e.agent}/budget",
        json={"max_usd_day": 0.30, "warn_pct": 99},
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

    # Missing usage on a USD-budgeted agent must be tracked as unknown cost, not zero.
    e.admin.post(
        f"/v1/agents/{e.agent}/budget",
        json={"max_usd_day": 1.00, "warn_pct": 90},
    )
    r_unknown = _req(e, "files.read", gid)
    assert r_unknown.status_code == 200, r_unknown.text
    assert r_unknown.json()["decision"] == "MONITOR"
    assert r_unknown.json()["code"] == "BUDGET_COST_UNKNOWN"
    budgets = e.admin.get("/v1/budgets").json()["items"]
    mine = next(item for item in budgets if item["agent"] == e.agent)
    assert mine["unknown_cost_calls_24h"] == 1


def test_budget_estimates_tokens_when_usage_omitted(fw_env):
    e = fw_env
    gid = _grant(e, "files.read", "notlar.txt")
    e.admin.post(
        f"/v1/agents/{e.agent}/budget",
        json={"max_tokens_day": 500, "warn_pct": 80},
    )
    res = _req(e, "files.read", gid)
    assert res.status_code == 200, res.text
    budgets = e.admin.get("/v1/budgets").json()["items"]
    mine = next(item for item in budgets if item["agent"] == e.agent)
    assert mine["used_tokens_24h"] >= 1


def test_ml_calibrate_endpoint(env):
    pytest.importorskip("sklearn")
    assert env.staff.post("/v1/ml/calibrate", json={"source": "synthetic"}).status_code == 403
    res = env.admin.post("/v1/ml/calibrate", json={"source": "synthetic"})
    assert res.status_code == 200, res.text
    body = res.json()
    assert 0.45 <= body["recommended"] <= 0.80
    assert body["train"] > 0 and body["test"] > 0
    assert len(body["points"]) == 8
    assert {"threshold", "flagged", "matches", "false_positives", "precision", "recall", "f1"} <= set(
        body["points"][0]
    )


def test_isolated_multi_tenant_ui_cookies_and_size_limits(tmp_path):
    for bad in ("", "Default", "admin", "../escape", "a", "bad_slug", "foo--bar"):
        with pytest.raises(ValueError):
            validate_slug(bad)

    t1 = provision_tenant(
        "acme-co", store="acme_store", admin_name="acmeadmin", password=PASS, root=tmp_path
    )
    t2 = provision_tenant(
        "beta-co", store="beta_store", admin_name="betaadmin", password=PASS, root=tmp_path
    )
    assert t1["db_url"] != t2["db_url"]
    assert [t["slug"] for t in list_tenants(root=tmp_path)] == ["acme-co", "beta-co"]

    app_a = create_app(connect(t1["db_url"]), Orders("acme_store", {}))
    app_b = create_app(connect(t2["db_url"]), Orders("beta_store", {}))
    parent = create_multi_tenant_app({"acme-co": app_a, "beta-co": app_b})
    client = TestClient(parent)

    headers = {
        "Host": "127.0.0.1:8765",
        "Origin": "http://127.0.0.1:8765",
        "X-AgentGate": "1",
    }
    assert client.get("/health").json() == {"tenants": ["acme-co", "beta-co"]}

    # Relative assets work cleanly under tenant prefix.
    html = client.get("/t/acme-co/", headers=headers)
    assert html.status_code == 200
    assert 'href="./style.css"' in html.text
    assert 'src="./workspace.js"' in html.text
    for asset in ("mark.svg", "style.css", "insights.js", "firewall.js", "actions.js", "versions.js", "workspace.js"):
        assert client.get(f"/t/acme-co/{asset}", headers=headers).status_code == 200

    # Login simultaneously to BOTH tenants in the same browser client.
    auth.attempts.clear()
    ok_a = client.post("/t/acme-co/v1/login", json={"name": "acmeadmin", "password": PASS}, headers=headers)
    ok_b = client.post("/t/beta-co/v1/login", json={"name": "betaadmin", "password": PASS}, headers=headers)
    assert ok_a.status_code == 200 and ok_b.status_code == 200
    assert "Path=/t/acme-co" in ok_a.headers["set-cookie"]
    assert "Path=/t/beta-co" in ok_b.headers["set-cookie"]

    # Both sessions remain valid simultaneously, and cross-tenant credentials fail.
    assert client.get("/t/acme-co/v1/state", headers=headers).status_code == 200
    assert client.get("/t/beta-co/v1/state", headers=headers).status_code == 200
    assert client.post("/t/beta-co/v1/login", json={"name": "acmeadmin", "password": PASS}, headers=headers).status_code == 401

    # Logging out of beta-co MUST NOT affect acme-co.
    assert client.post("/t/beta-co/v1/logout", json={}, headers=headers).status_code == 200
    assert client.get("/t/beta-co/v1/state", headers=headers).status_code == 401
    assert client.get("/t/acme-co/v1/state", headers=headers).status_code == 200

    # Sub-app request size limits apply correctly (>8192 bytes allowed on /firewall/evaluate).
    eval_res = client.post(
        "/t/acme-co/v1/firewall/evaluate",
        json={"tool": "files.read", "resource": "note.txt", "sample_text": "x" * 12000},
        headers=headers,
    )
    assert eval_res.status_code == 200, eval_res.text


def test_pg_tenant_helpers_mask_credentials(monkeypatch):
    monkeypatch.setenv("AGENTGATE_DB", "postgresql+psycopg://postgres:SuperSecretPass@db:5432/agentgate")
    monkeypatch.delenv("AGENTGATE_POSTGRES_URL", raising=False)
    resolved = resolve_pg_url()
    assert resolved and resolved.startswith("postgresql+psycopg://")
    masked = safe_db_label(resolved)
    assert "SuperSecretPass" not in masked
    assert "***@db:5432" in masked

    with patch("psycopg.connect") as fake_connect:
        fake_conn = fake_connect.return_value.__enter__.return_value
        fake_conn.execute.return_value.fetchall.return_value = [
            ("tenant_alpha",),
            ("tenant_beta",),
        ]
        found = list_tenants()
        assert [t["slug"] for t in found] == ["alpha", "beta"]
        assert all("SuperSecretPass" not in t["display_target"] for t in found)
