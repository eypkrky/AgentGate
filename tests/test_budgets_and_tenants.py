"""Tests for per-agent token/USD budgets, ML threshold calibration, and isolated tenants."""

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

    # Usage totals must not include the blocked request.
    budgets = e.admin.get("/v1/budgets").json()["items"]
    mine = next(item for item in budgets if item["agent"] == e.agent)
    assert mine["used_tokens_24h"] == 80
    assert abs(mine["used_usd_24h"] - 0.06) < 1e-6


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
    assert len(body["points"]) == 8
    assert {"threshold", "flagged", "matches", "false_positives", "precision", "recall", "f1"} <= set(
        body["points"][0]
    )


def test_isolated_multi_tenant_provisioning_and_routing(tmp_path):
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
    listed = list_tenants(root=tmp_path)
    assert [t["slug"] for t in listed] == ["acme-co", "beta-co"]

    # Verify each tenant runs with strictly isolated databases and stores.
    app_a = create_app(connect(t1["db_url"]), Orders("acme_store", {}))
    app_b = create_app(connect(t2["db_url"]), Orders("beta_store", {}))
    parent = create_multi_tenant_app({"acme-co": app_a, "beta-co": app_b})
    client = TestClient(parent)

    health = client.get("/health")
    assert health.status_code == 200
    assert health.json() == {"tenants": ["acme-co", "beta-co"]}

    # Each tenant's admin can only log into their own tenant database.
    headers = {"Host": "127.0.0.1:8765", "Origin": "http://127.0.0.1:8765", "X-AgentGate": "1"}
    auth.attempts.clear()
    ok_a = client.post(
        "/t/acme-co/v1/login",
        json={"name": "acmeadmin", "password": PASS},
        headers=headers,
    )
    assert ok_a.status_code == 200
    cross = client.post(
        "/t/beta-co/v1/login",
        json={"name": "acmeadmin", "password": PASS},
        headers=headers,
    )
    assert cross.status_code == 401
