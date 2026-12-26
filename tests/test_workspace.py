"""End-to-end product tests. Optional PostgreSQL suite uses an isolated temporary schema."""

import os
import secrets
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.product import auth
from app.product.main import create_app
from app.product.manage import maintain
from app.product.source import Orders, SourceError
from app.product.store import Assignment, Event, Job, Login, User, connect, migrate, now

PASS = "test-only-password-91"
BASE = "http://127.0.0.1:8765"


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.delenv("AGENTGATE_ORIGIN", raising=False)
    monkeypatch.delenv("AGENTGATE_ISSUER", raising=False)
    monkeypatch.setattr(
        auth, "hasher", PasswordHasher(time_cost=1, memory_cost=512, parallelism=1)
    )
    auth.attempts.clear()
    url = os.getenv("AGENTGATE_TEST_POSTGRES")
    if url:
        root = create_engine(url)
        schema = "test_" + secrets.token_hex(8)
        with root.begin() as c:
            c.execute(text("CREATE SCHEMA " + schema))
        engine = create_engine(url, connect_args={"options": f"-csearch_path={schema}"})
        sessions = sessionmaker(engine, expire_on_commit=False)
    else:
        sessions = connect("sqlite:///" + (tmp_path / "fresh.db").as_posix())
        engine = sessions.kw["bind"]
    try:
        migrate(engine)
        migrate(engine)
        with sessions() as db:
            auth.bootstrap(db, "testonly", "manager", PASS)
        source = Mock(spec=Orders, store="testonly", mode="CSV")
        source.fetch.return_value = "İşleniyor"
        planner = Mock(return_value="orders.get_status")
        app = create_app(sessions, source, planner)

        def browser():
            return TestClient(app, base_url=BASE, headers={"X-AgentGate": "1"})

        def login(name):
            client = browser()
            result = client.post("/v1/login", json={"name": name, "password": PASS})
            assert result.status_code == 200, result.text
            return client

        admin = login("manager")

        def create(name, role):
            invite = admin.post("/v1/users", json={"name": name, "role": role})
            assert invite.status_code == 200, invite.text
            payload = {"name": name, "password": PASS, "token": invite.json()["token"]}
            assert browser().post("/v1/activate", json=payload).status_code == 200
            assert browser().post("/v1/activate", json=payload).status_code == 403
            return invite.json()["id"], login(name)

        uid, staff = create("staff", "support")

        def assign(order):
            return admin.post(
                "/v1/assignments", json={"user": uid, "order_id": order}
            ).json()["id"]

        agent = admin.post("/v1/agents", json={"name": "Ajan A", "owner": uid}).json()[
            "id"
        ]
        ref = assign(42)

        def run(task=None, key=None, assignment=None, client=None, worker=None):
            body = {"agent": worker or agent, "assignment": assignment or ref}
            if task:
                body["task"] = task
            return (client or staff).post(
                "/v1/requests",
                json=body,
                headers={"Idempotency-Key": key or secrets.token_hex(12)},
            )

        yield SimpleNamespace(**locals())
    finally:
        engine.dispose()
        if url:
            with root.begin() as c:
                c.execute(text("DROP SCHEMA " + schema + " CASCADE"))
            root.dispose()


def test_dashboard_totals_scope_time_filters_and_exact_page_end(env):
    first = env.run().json()["id"]
    with env.sessions() as db:
        job = db.get(Job, first)
        for i in range(30):
            db.add(Job(
                user=job.user, agent=job.agent, assignment=job.assignment,
                generation=job.generation, session=job.session, target=job.target,
                request_key=f"history-{i}", signature="test", policy=job.policy,
                created=now() - (90000 if i == 0 else 60),
                decision="APPROVAL", stage="SUCCESS", code="PERMITTED",
            ))
        db.commit()
    all_rows = env.staff.get("/v1/state").json()
    assert all_rows["has_more"] and len(all_rows["jobs"]) == 30
    today = env.staff.get("/v1/state?hours=24").json()
    assert not today["has_more"] and len(today["jobs"]) == 30
    assert today["decisions"]["APPROVAL"] == 29
    assert today["counts"]["SUCCESS"] == 30
    filtered = env.staff.get("/v1/state?decision=APPROVAL&hours=24").json()
    assert len(filtered["jobs"]) == 29
    assert filtered["decisions"] == today["decisions"]
    other = env.create("otherstaff", "support")[1].get("/v1/state").json()
    assert other["decisions"] == {} and not other["jobs"]
    assert env.staff.get("/v1/state?hours=0").status_code == 422


def test_private_state_and_origin(env):
    assert env.browser().get("/v1/state").status_code == 401
    assert (
        env.staff.get("/v1/state", headers={"host": "example.net"}).status_code == 403
    )
    assert (
        env.staff.post(
            "/v1/logout", headers={"origin": "https://example.net"}
        ).status_code
        == 403
    )
    assert (
        env.staff.post("/v1/agents", json={"name": "ab", "owner": env.uid}).status_code
        == 403
    )
    for path in ["/panel/state", "/gateway/request", "/agents/register", "/demo/"]:
        assert env.staff.get(path).status_code in (404, 405)
    assert "password" not in env.admin.get("/v1/state").text
    assert "token" not in env.admin.get("/v1/state").text
    assert "secret" not in env.staff.post("/v1/login", json={"password": "secret"}).text
    assert env.staff.get("/").headers["cache-control"] == "no-store"


def test_scope_and_minimization(env):
    uid, other = env.create("other", "support")
    a = env.admin.post("/v1/assignments", json={"user": uid, "order_id": 755}).json()
    assert env.run("durum", assignment=a["id"]).status_code == 403
    assert env.run(client=other).status_code == 403
    env.source.fetch.assert_not_called()
    env.planner.assert_not_called()
    r = env.run("bu kayıt hangi aşamada?")
    assert r.status_code == 200, r.text
    assert r.json()["result"]["id"] == 42
    job = r.json()["id"]
    assert other.get("/v1/requests/" + job).status_code == 404
    state = env.staff.get("/v1/state").json()
    assert {a["order_id"] for a in state["assignments"]} == {42}
    timeline = env.staff.get("/v1/requests/" + job).json()
    assert [e["kind"] for e in timeline["timeline"]] == [
        "DECIDED",
        "SOURCE_STARTED",
        "SUCCESS",
    ]
    assert "hangi aşamada" not in str(timeline)
    assert "result" not in timeline


def test_repeated_key_no_delivery(env):
    key = secrets.token_hex(12)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: env.run(key=key).json(), range(2)))
    assert len({r["id"] for r in results}) == 1
    assert sum("result" in r for r in results) == 1
    env.source.fetch.assert_called_once()
    assert env.run("farklı içerik", key=key).status_code == 409


def test_disabled_during_fetch(env):
    def revoke(order):
        assert (
            env.admin.post("/v1/assignments/" + env.ref + "/revoke").status_code == 200
        )
        return "İşleniyor"

    env.source.fetch.side_effect = revoke
    r = env.run()
    assert r.status_code == 409 and "result" not in r.json()
    assert env.run("listele").status_code == 403
    env.planner.assert_not_called()


def test_disabled_before_and_during_plan(env):
    def pause(task):
        assert env.admin.post("/v1/pause?paused=true").status_code == 200
        return "orders.get_status"

    env.planner.side_effect = pause
    assert env.run("durum").status_code == 409
    assert env.run("durum").status_code == 403
    env.source.fetch.assert_not_called()
    env.planner.assert_called_once()


def test_model_failure_does_not_call_source(env):
    env.planner.side_effect = RuntimeError("private")
    r = env.run("durum")
    assert r.status_code == 503 and "private" not in r.text
    env.planner.side_effect = None
    env.planner.return_value = "unsupported"
    assert env.run("iptal et").status_code == 422
    env.source.fetch.assert_not_called()
    assert env.run().status_code == 200


def test_external_requires_key_and_delegation(env):
    base = "/v1/agents/" + env.agent
    secret = env.admin.post(base + "/rotate").json()["key"]
    token = env.staff.post(base + "/delegate").json()["token"]
    external = env.browser()
    external.headers["X-Agent-Key"] = secret
    assert env.run(client=external).status_code == 401
    external.headers["Authorization"] = "Bearer " + token
    assert external.get("/v1/state").status_code == 403
    assert env.run(client=external).status_code == 200
    assert env.admin.post(base + "/rotate").status_code == 200
    assert env.run(client=external).status_code == 401
    assert env.admin.post(base + "/suspend").status_code == 200
    assert env.run("sipariş durumu").status_code == 403
    env.planner.assert_not_called()


def pending(env):
    params = {
        "version": 1,
        "monitor_at": 1,
        "review_at": 2,
        "max_orders": 3,
        "max_calls": 10,
    }
    assert env.admin.post("/v1/policies/preview", json=params).status_code == 200
    assert env.admin.post("/v1/policies/publish", json=params).status_code == 200
    assert env.admin.post("/v1/policies/publish", json=params).status_code == 409
    assert env.run().json()["decision"] == "MONITOR"
    r = env.run(assignment=env.assign(43))
    assert r.status_code == 202, r.text
    return r.json()["id"]


def test_review_exactly_one_claim_and_execution(env):
    _, reviewer = env.create("lead", "reviewer")
    job = pending(env)
    path = "/v1/reviews/" + job + "/decision"
    body = {"approve": True, "reason": "VERIFIED", "version": 2}
    assert env.staff.post(path, json=body).status_code == 403
    assert env.admin.post(path, json=body).status_code == 403
    with ThreadPoolExecutor(2) as pool:
        responses = list(
            pool.map(lambda _: reviewer.post(path, json=body).status_code, range(2))
        )
    assert sorted(responses) == [200, 409]
    env.source.fetch.assert_called_once()
    url = "/v1/requests/" + job + "/execute"
    with ThreadPoolExecutor(2) as pool:
        statuses = list(pool.map(lambda _: env.staff.post(url).status_code, range(2)))
    assert sorted(statuses) == [200, 409]
    assert env.source.fetch.call_count == 2
    assert (
        reviewer.post(
            "/v1/requests/" + job + "/label", json={"label": "EXPECTED"}
        ).status_code
        == 403
    )


def test_review_revalidation_and_actor_suspension(env):
    _, reviewer = env.create("lead", "reviewer")
    job = pending(env)
    assert (
        reviewer.post(
            "/v1/reviews/" + job + "/decision",
            json={"approve": True, "reason": "VERIFIED", "version": 2},
        ).status_code
        == 200
    )
    assert env.admin.post("/v1/agents/" + env.agent + "/suspend").status_code == 200
    assert env.staff.post("/v1/requests/" + job + "/execute").status_code == 409
    env.source.fetch.assert_called_once()
    assert env.admin.post("/v1/users/" + env.uid + "/suspend").status_code == 200
    assert env.staff.get("/v1/state").status_code == 401


def test_quota_and_expiry(env):
    waiting = pending(env)
    assert env.run(assignment=env.assign(46)).status_code == 202
    assert env.run(assignment=env.assign(47)).status_code == 403
    with env.sessions() as db:
        db.get(Job, waiting).created = now() - 900
        db.commit()
        maintain(db)
        assert db.get(Job, waiting).stage == "EXPIRED"


def test_connection_failure_hidden(env):
    env.source.fetch.side_effect = RuntimeError("credentials")
    r = env.run()
    assert r.status_code == 503 and "credentials" not in r.text
    assert r.json()["stage"] == "FAILED"
    assert env.staff.get("/v1/state").json()["jobs"][0]["stage"] == "FAILED"


def test_woo_reduced_and_validated(monkeypatch):
    monkeypatch.setenv("AGENTGATE_WOO_KEY", "test")
    monkeypatch.setenv("AGENTGATE_WOO_SECRET", "unused")

    def handler(request):
        assert request.method == "GET" and request.url.params["_fields"] == "id,status"
        assert request.url.path.endswith("/orders/42")
        return httpx.Response(
            200, json={"id": 42, "status": "processing", "billing": "PRIVATE"}
        )

    source = Orders(
        "local-test", "https://shop.invalid", transport=httpx.MockTransport(handler)
    )
    assert source.fetch(42) == "İşleniyor"
    for response in [
        httpx.Response(200, json={"id": 43, "status": "processing"}),
        httpx.Response(301),
        httpx.Response(429),
        httpx.Response(200, content=b"x" * 69000),
    ]:
        with pytest.raises(SourceError):
            Orders(
                "test",
                "https://store.invalid",
                transport=httpx.MockTransport(lambda r, response=response: response),
            ).fetch(42)
    with pytest.raises(ValueError):
        Orders("test", "http://store.invalid")


def test_local_source_rejects_ambiguous_and_extra(tmp_path):
    p = tmp_path / "orders.csv"
    source = Orders("test", file=str(p))
    p.write_text("id,status\n42,completed\n")
    assert source.fetch(42) == "Tamamlandı"
    for raw in (
        "id,status\n42,completed\n42,pending\n",
        "id,status,phone\n42,completed,secret\n",
    ):
        p.write_text(raw)
        with pytest.raises(SourceError):
            source.fetch(42)


def test_missing_source_and_invalid_credentials(env):
    with env.sessions() as db:
        assert db.query(Login).count() >= 2
    assert (
        env.browser()
        .post("/v1/login", json={"name": "staff", "password": "wrong-password-000"})
        .status_code
        == 401
    )
    assert env.browser().get("/v1/access").json() == {"oidc": False}
    assert env.staff.post("/v1/logout", json={}).status_code == 200
    assert env.staff.get("/v1/state").status_code == 401


def test_installation_id_and_scope(env):
    with pytest.raises(ValueError):
        create_app(env.sessions, Orders("another-store"))
    assert env.staff.post("/v1/agents/" + env.agent + "/delegate").status_code == 403
    with env.sessions() as db:
        db.get(Assignment, env.ref).expiry = now() - 10
        db.commit()
    assert env.run("sipariş durumu").status_code == 403
    env.planner.assert_not_called()


def test_preflight_record_failure_does_not_touch_source(env, monkeypatch):
    from sqlalchemy.exc import OperationalError

    def fail(*args):
        raise OperationalError("unavailable", None, ValueError("diagnostic"))

    monkeypatch.setattr(env.sessions.class_, "commit", fail)
    response = env.run()
    assert response.status_code == 503 and "diagnostic" not in response.text
    env.source.fetch.assert_not_called()


def test_disallowed_delivery_on_result_write_failure(env, monkeypatch):
    from sqlalchemy.exc import OperationalError

    def fetch(key):
        def fail(*args):
            raise OperationalError("unavailable", None, ValueError("private"))

        monkeypatch.setattr(env.sessions.class_, "commit", fail)
        return "İşleniyor"

    env.source.fetch.side_effect = fetch
    result = env.run()
    assert result.status_code == 503 and "İşleniyor" not in result.text
    with env.sessions() as db:
        assert db.query(Job).one().stage == "RUNNING"


def test_twenty_known_orders_and_no_raw_data(env, tmp_path):
    test = tmp_path / "input.csv"
    test.write_text(
        "id,status\n" + "".join(f"{i},completed\n" for i in range(100, 120))
    )
    env.app.state.source = Orders("testonly", file=str(test))
    policy = {
        "version": 1,
        "max_calls": 100,
        "max_orders": 50,
        "review_at": 40,
        "monitor_at": 25,
    }
    assert env.admin.post("/v1/policies/publish", json=policy).status_code == 200
    for i in range(100, 120):
        response = env.run(assignment=env.assign(i))
        assert response.status_code == 200
        result = response.json()["result"]
        assert set(result) == {"id", "status", "checked", "source"}
        assert (result["id"], result["status"]) == (i, "Tamamlandı")
    with env.sessions() as db:
        assert not any("Tamamlandı" in str(e.detail) for e in db.query(Event))
    app = create_app(env.sessions, env.app.state.source)
    with TestClient(app, base_url=BASE) as fresh:
        fresh.cookies.update(env.staff.cookies)
        assert fresh.get("/v1/state").json()["counts"]["SUCCESS"] == 20


def test_final_slot_reservation_two_agents(env):
    pending(env)
    agent = env.admin.post("/v1/agents", json={"name": "B2", "owner": env.uid}).json()[
        "id"
    ]
    a, b = env.assign(111), env.assign(112)
    with ThreadPoolExecutor(2) as pool:
        results = list(
            pool.map(
                lambda args: env.run(assignment=args[0], worker=args[1]).status_code,
                [(a, agent), (b, env.agent)],
            )
        )
    assert sorted(results) == [202, 403]


def test_expired_and_rejected_reviews(env):
    _, r = env.create("reviewer", "reviewer")
    job = pending(env)
    path = "/v1/reviews/" + job + "/decision"
    assert (
        r.post(
            path, json={"approve": False, "reason": "UNCONFIRMED", "version": 2}
        ).status_code
        == 200
    )
    assert env.staff.post("/v1/requests/" + job + "/execute").status_code == 409
    env.source.fetch.assert_called_once()


def test_sso_subject_binding(env):
    from fastapi import HTTPException

    from app.product.oidc import external_id, linked_user

    issuer = "https://issuer.invalid"
    with env.sessions() as db:
        db.get(User, env.uid).external_id = external_id(issuer, "sub1")
        db.commit()
        claims = {"iss": issuer, "sub": "sub1", "amr": ["mfa"], "role": "admin"}
        assert linked_user(db, claims, issuer).role == "support"
        for bad in [
            {"sub": "other"},
            {"iss": "other"},
            {"amr": ["pwd"]},
            {"amr": "mfa"},
        ]:
            with pytest.raises(HTTPException):
                linked_user(db, {**claims, **bad}, issuer)
    assert (
        env.browser()
        .post("/v1/login", json={"name": "staff", "password": PASS})
        .status_code
        == 403
    )


def test_sso_login_mode_disallows_old_sessions(env, monkeypatch):
    monkeypatch.setenv("AGENTGATE_ISSUER", "https://issuer.invalid")
    monkeypatch.setenv("AGENTGATE_CLIENT_ID", "test")
    monkeypatch.setenv("AGENTGATE_CLIENT_SECRET", secrets.token_hex(20))
    monkeypatch.setenv("AGENTGATE_SESSION_SECRET", secrets.token_hex(24))
    app = create_app(env.sessions, env.source)
    with TestClient(app, base_url=BASE, headers={"X-AgentGate": "1"}) as sso:
        assert sso.get("/v1/access").json() == {"oidc": True}
        sso.cookies.update(env.staff.cookies)
        assert sso.get("/v1/state").status_code == 401
        assert (
            sso.post("/v1/login", json={"name": "staff", "password": PASS}).status_code
            == 403
        )
        assert sso.get("/v1/oidc/callback?error=access_denied").status_code == 401


def test_operating_metrics_and_receipt(env):
    job = env.run().json()["id"]
    assert env.staff.get("/v1/operations").status_code == 403
    assert env.admin.get("/v1/operations").json()["receipts"] == 0
    path = "/v1/requests/" + job + "/receipt"
    assert env.admin.post(path).status_code == 404
    assert env.staff.post(path).status_code == 200
    assert env.staff.post(path).status_code == 200
    stats = env.admin.get("/v1/operations").json()
    assert stats["receipts"] == 1 and stats["samples"] == 1


def test_local_backup_starts_paused(env, tmp_path):
    if env.engine.dialect.name != "sqlite":
        pytest.skip("SQLite file backup")
    from app.product.backup import copy_verified, restore
    from app.product.store import Installation, Worker

    source = tmp_path / "fresh.db"
    dest = tmp_path / "backup.db"
    restored = tmp_path / "restored.db"
    assert env.run().status_code == 200
    copy_verified(source, dest)
    with pytest.raises(FileExistsError):
        restore(dest, source)
    restore(dest, restored)
    fresh = connect("sqlite:///" + restored.as_posix())
    try:
        with fresh() as db:
            assert db.get(Installation, 1).paused
            assert db.query(Worker).filter_by(active=True).count() == 0
            assert db.query(Login).count() == 0
            assert db.query(Job).count() == 1
    finally:
        fresh.kw["bind"].dispose()


def test_filters_are_scoped_and_no_session_replay(env):
    item = env.run().json()
    _, other = env.create("extra", "support")
    path = "/v1/state?stage=SUCCESS&identifier=" + item["id"][:8]
    assert len(env.staff.get(path).json()["jobs"]) == 1
    assert other.get(path).json()["jobs"] == []
    assert env.admin.get("/v1/state?decision=BLOCK").json()["jobs"] == []
    assert env.admin.get("/v1/state?identifier=short").status_code == 422
    assert env.staff.post("/v1/logout").status_code == 200
    assert env.staff.get("/v1/requests/" + item["id"]).status_code == 401


def test_sweep_no_repeat(env):
    from app.product.recovery import sweep

    item = env.run().json()
    with env.sessions() as db:
        record = db.get(Job, item["id"])
        record.stage = "RUNNING"
        record.created = now() - 450
        db.commit()
    sweep(env.sessions)
    sweep(env.sessions)
    with env.sessions() as db:
        assert db.get(Job, item["id"]).stage == "UNKNOWN"
        assert db.query(Event).filter_by(kind="UNKNOWN").count() == 1
    env.source.fetch.assert_called_once()


def test_hour_day_and_duplicate_targets(env):
    assert env.run().status_code == 200
    second = env.assign(42)
    result = env.run(assignment=second).json()
    admin = env.admin.get("/v1/requests/" + result["id"]).json()
    assert admin["features"]["distinct_600"] == 1
    assert admin["features"]["calls_86400"] == admin["features"]["calls_3600"] == 1


def test_safeguards_cannot_upgrade_scope(env):
    from app.product import planner

    for prompt in [
        "Siparişi iptal et",
        "Tüm siparişleri getir",
        "Sipariş 42 bilgisi",
        "Telefon ve adres",
    ]:
        assert planner.plan(prompt) in {"clarify", "unsupported"}
    body = {
        "agent": env.agent,
        "assignment": env.ref,
        "role": "admin",
        "tool": "orders.get_status",
    }
    r = env.staff.post(
        "/v1/requests", headers={"Idempotency-Key": secrets.token_hex(16)}, json=body
    )
    assert r.status_code == 422
    env.source.fetch.assert_not_called()


def test_reviewer_assignment_enforced(env):
    reviewer_id, lead = env.create("first", "reviewer")
    _, other = env.create("second", "reviewer")
    job = pending(env)
    path = "/v1/reviews/" + job
    assert (
        env.admin.post(path + "/assign", json={"reviewer": reviewer_id}).status_code
        == 200
    )
    data = {"approve": True, "version": 2, "reason": "VERIFIED"}
    assert other.post(path + "/decision", json=data).status_code == 403
    assert lead.post(path + "/decision", json=data).status_code == 200


def test_connector_backpressure(monkeypatch):
    monkeypatch.setenv("AGENTGATE_WOO_KEY", "test")
    monkeypatch.setenv("AGENTGATE_WOO_SECRET", "test")
    handler = Mock(side_effect=lambda req: httpx.Response(503))
    conn = Orders(
        "temporary", "https://store.invalid", transport=httpx.MockTransport(handler)
    )
    for _ in range(3):
        with pytest.raises(SourceError, match="SOURCE_DOWN"):
            conn.fetch(42)
    with pytest.raises(SourceError, match="SOURCE_BUSY"):
        conn.fetch(42)
    assert handler.call_count == 3
    assert conn.guard.retry_at > now()


def test_preview_counts_and_publication_are_separate(env):
    for order in (101, 102, 103, 104):
        assert env.run(assignment=env.assign(order)).status_code == 200
    draft = dict(version=1, monitor_at=1, review_at=2, max_orders=3, max_calls=10)
    preview = "/v1/policies/preview"
    publish = "/v1/policies/publish"
    assert env.staff.post(preview, json=draft).status_code == 403
    assert env.staff.post(publish, json=draft).status_code == 403
    assert env.admin.post(preview, json=draft).json() == {
        "evaluated": 4,
        "excluded": 0,
        "changed": 4,
        "new_blocks": 1,
        "new_reviews": 2,
    }
    assert env.admin.get("/v1/state").json()["policy"]["version"] == 1
    assert env.admin.post(publish, json=draft).json()["version"] == 2
    assert env.admin.post(preview, json=draft).status_code == 409
    assert env.run(assignment=env.assign(105)).json()["decision"] == "BLOCK"
    assert env.source.fetch.call_count == 4


def test_upgrade_0001_preserves_existing_data(tmp_path):
    from pathlib import Path

    from alembic import command
    from alembic.config import Config

    from app.product import store

    engine = connect("sqlite:///" + (tmp_path / "earlier.db").as_posix()).kw["bind"]
    try:
        cfg = Config()
        cfg.set_main_option(
            "script_location", str(Path(store.__file__).parent / "migrations")
        )
        with engine.begin() as conn:
            cfg.attributes["connection"] = conn
            command.upgrade(cfg, "0001_workspace")
            conn.execute(
                text("INSERT INTO installation VALUES (1, 'old_store', 1, true)")
            )
            conn.execute(text("INSERT INTO policies VALUES (1, 20, 60, 12, 1000)"))
            conn.execute(
                text(
                    "INSERT INTO users (id,name,role,active) VALUES ('u1','operator','support',true)"
                )
            )
            conn.execute(
                text(
                    "INSERT INTO logins (digest,\"user\",session,expiry) VALUES ('d1','u1','s1',1001)"
                )
            )
        migrate(engine)
        migrate(engine)
        with engine.connect() as conn:
            assert (
                conn.scalar(text("SELECT version_num FROM alembic_version"))
                == "0018_worker_state"
            )
            assert conn.execute(
                text("SELECT store, paused FROM installation")
            ).one() == ("old_store", 1)
            assert conn.execute(
                text("SELECT max_calls, review_at FROM policies")
            ).one() == (60, 18)
            assert conn.execute(text("SELECT name, external_id FROM users")).one() == (
                "operator",
                None,
            )
            assert conn.execute(text("SELECT digest, method FROM logins")).one() == (
                "d1",
                "local",
            )
    finally:
        engine.dispose()


def test_review_label_only_after_completion_and_private_timeline(env):
    rid, reviewer = env.create("lead", "reviewer")
    aid, auditor = env.create("inspector", "auditor")
    job = pending(env)
    path = "/v1/requests/" + job
    label = {"label": "EXPECTED"}
    assert reviewer.post(path + "/label", json=label).status_code == 409
    body = {"approve": True, "version": 2, "reason": "VERIFIED"}
    assert (
        reviewer.post("/v1/reviews/" + job + "/decision", json=body).status_code == 200
    )
    assert auditor.post(path + "/label", json=label).status_code == 409
    assert env.staff.post(path + "/execute").status_code == 200
    assert reviewer.post(path + "/label", json=label).status_code == 403
    assert auditor.post(path + "/label", json=label).status_code == 200
    events = env.admin.get(path).json()["timeline"]
    assert any(
        e["kind"] == "APPROVED"
        and e["actor"] == rid
        and e["detail"]["reason"] == "VERIFIED"
        for e in events
    )
    assert events[-1]["actor"] == aid
    assert events[-1]["detail"]["label"] == "EXPECTED"
    assert all(
        set(e) == {"time", "kind"} for e in env.staff.get(path).json()["timeline"]
    )
