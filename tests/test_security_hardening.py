"""Security hardening tests for login limits, proposal quotas, grants, OIDC, TZ, and workspace dir."""

import os
from types import SimpleNamespace

import pytest
from test_workspace import PASS
from test_workspace import env as env

from app.product import auth, insights
from app.product.desktop import text_creator, text_reader
from app.product.main import create_app
from app.product.oidc import external_id
from app.product.proposals import Proposal, Proposals
from app.product.store import User, now
from app.product.tools import Registry, order_tool


def test_login_rate_limit_is_scoped_per_user_and_ip(env):
    limiter = auth.LoginLimiter(per_user=3, per_ip=5, total=100)
    # Exhaust victim's account limit from IP 1
    for _ in range(3):
        limiter.check(user="victim", ip="10.0.0.1")
    with pytest.raises(Exception) as exc:
        limiter.check(user="victim", ip="10.0.0.2")
    assert exc.value.status_code == 429
    # Unrelated manager from another IP is NOT locked out!
    limiter.check(user="manager", ip="10.0.0.9")


def test_login_endpoint_does_not_lock_out_other_accounts(env):
    for _ in range(10):
        r = env.browser().post(
            "/v1/login", json={"name": "victim-user", "password": "wrong-password-1"}
        )
        assert r.status_code == 401
    blocked = env.browser().post(
        "/v1/login", json={"name": "victim-user", "password": "wrong-password-2"}
    )
    assert blocked.status_code == 429
    # Manager can still log in cleanly!
    ok = env.browser().post("/v1/login", json={"name": "manager", "password": PASS})
    assert ok.status_code == 200


def test_proposal_pool_quotas_and_expiry_eviction():
    pool = Proposals()
    # Expired entries are evicted on insert
    expired_job = SimpleNamespace(
        id="exp0", user="u1", agent="a1", created=now() - 1000
    )
    assert pool.add(expired_job, Proposal("old"))
    # Single agent cannot exceed MAX_PER_AGENT (8)
    for i in range(8):
        job = SimpleNamespace(id=f"a1_{i}", user="u1", agent="a1", created=now())
        assert pool.add(job, Proposal("draft"))
    overflow = SimpleNamespace(id="a1_over", user="u1", agent="a1", created=now())
    assert not pool.add(overflow, Proposal("draft"))
    # Same user with a second agent can still add up to MAX_PER_USER (16)
    for i in range(8):
        job = SimpleNamespace(id=f"a2_{i}", user="u1", agent="a2", created=now())
        assert pool.add(job, Proposal("draft"))
    user_overflow = SimpleNamespace(
        id="a3_over", user="u1", agent="a3", created=now()
    )
    assert not pool.add(user_overflow, Proposal("draft"))
    # Unrelated user is NOT blocked by u1!
    other_user = SimpleNamespace(id="u2_0", user="u2", agent="a9", created=now())
    assert pool.add(other_user, Proposal("other"))


def test_windows_case_insensitive_duplicate_file_grant(env, tmp_path):
    if os.name != "nt":
        pytest.skip("Case-insensitive grant collision is Windows-specific.")
    folder = tmp_path / "docs"
    env.app.state.registry = Registry(
        [order_tool(lambda: env.app.state.source), text_reader(folder), text_creator(folder)]
    )
    first = env.admin.post(
        "/v1/grants",
        json={"agent": env.agent, "tool": "files.read", "resource": "notlar.txt"},
    )
    assert first.status_code == 200
    second = env.admin.post(
        "/v1/grants",
        json={"agent": env.agent, "tool": "files.read", "resource": "NOTLAR.txt"},
    )
    assert second.status_code == 409


def test_oidc_linked_user_has_uniform_403_no_password_oracle(env):
    issuer = "https://idp.example.invalid"
    with env.sessions() as db:
        user = db.get(User, env.uid)
        user.external_id = external_id(issuer, "sub-123")
        user.password = None
        db.commit()
    # Both wrong and previously valid passwords return uniform 403
    r1 = env.browser().post("/v1/login", json={"name": "staff", "password": PASS})
    r2 = env.browser().post(
        "/v1/login", json={"name": "staff", "password": "completely-wrong-pass"}
    )
    assert r1.status_code == 403 and r2.status_code == 403
    assert r1.json() == r2.json()


def test_configurable_timezone(monkeypatch):
    sample = 1_700_000_000  # 2023-11-14 22:13:20 UTC
    monkeypatch.setenv("AGENTGATE_TZ", "UTC")
    assert insights.configured_tz()[1] == "UTC"
    assert insights.day_name(sample) == "2023-11-14"
    utc_start = insights.day_start(sample)

    monkeypatch.setenv("AGENTGATE_TZ", "UTC+03:00")
    assert insights.day_name(sample) == "2023-11-15"
    assert insights.day_start(sample) == utc_start + 21 * 3600

    monkeypatch.setenv("AGENTGATE_TZ", "INVALID/TZ_NAME")
    with pytest.raises(ValueError):
        insights.configured_tz()


def test_workspace_dir_enables_tools_without_sqlite_heuristic(env, tmp_path, monkeypatch):
    ws = tmp_path / "custom_workspace"
    monkeypatch.setenv("AGENTGATE_WORKSPACE_DIR", str(ws))
    app = create_app(env.sessions, env.source)
    assert "files.read" in app.state.registry.tools
    assert "files.create" in app.state.registry.tools
    assert "files.update" in app.state.registry.tools
    assert "files.delete" in app.state.registry.tools
    assert "process.run" in app.state.registry.tools
    assert app.state.folder_name == "custom_workspace"
    assert (ws / "ornek.txt").is_file()
