import secrets

from test_workspace import env as env
from test_workspace import pending

from app.product import planner
from app.product.insights import DailyReport, day_start, generate_daily
from app.product.store import Event, Job, now


def test_alerts_isolated_and_dashboard_filtered(env):
    job = pending(env)
    _, auditor = env.create("auditor", "auditor")
    for path in ("activity", "reports", "download", "alerts"):
        assert env.staff.get("/v1/insights/" + path).status_code == 403
    for hours in (24, 168):
        data = env.admin.get(
            "/v1/insights/activity", params={"agent": env.agent, "hours": hours}
        ).json()
        assert len(data["bars"]) == (24 if hours == 24 else 7)
        assert sum(x["APPROVAL"] for x in data["bars"]) == 1
        assert data["profiles"][0]["count"] == 2
    assert not auditor.get(
        "/v1/insights/activity?user=" + secrets.token_hex(16)
    ).json()["jobs"]
    path = "/v1/insights/alerts"
    first = env.admin.get(path).json()
    assert first["unread"] == 2
    assert first["items"][0]["ref"] == job
    mark = first["items"][0]["id"]
    assert env.admin.post("/v1/insights/ack", json={"cursor": mark}).status_code == 200
    assert not env.admin.get(path).json()["unread"]
    assert auditor.get(path).json()["unread"] == 2
    assert not auditor.get(path + "?after=" + str(mark)).json()["items"]
    download = auditor.get("/v1/insights/download")
    assert download.json()["today"]["requests"] == 2
    assert "attachment" in download.headers["content-disposition"]
    assert env.uid not in download.text and job not in download.text


def test_daily_backfill_idempotent_and_private(env):
    env.run()
    with env.sessions() as db:
        db.query(Event).filter_by(kind="INSTALL").update({"created": now() - 2 * 86400})
        db.query(Job).update({"created": day_start(now()) - 1000})
        db.commit()
        for _ in range(2):
            generate_daily(db, day_start(now()) + 400)
            db.commit()
        assert db.query(DailyReport).count() == 2
        report = db.query(DailyReport).order_by(DailyReport.day.desc()).first()
        assert report.payload["requests"] == 1
        assert report.payload["decisions"] == {"ALLOW": 1}


def test_personal_baseline_separate_from_authorization(env):
    for _ in range(6):
        env.run()
    with env.sessions() as db:
        for i, j in enumerate(db.query(Job)):
            j.created = now() - 1000 - i * 600
        db.commit()
    for _ in range(8):
        result = env.run().json()
    assert result["decision"] == "ALLOW"
    obj = env.admin.get("/v1/requests/" + result["id"]).json()
    assert obj["features"]["usual_calls"] == 1
    assert obj["features"]["unusual_volume"]
    assert obj["risk"]["limits"]["calls"] == 60
    assert (
        env.admin.get("/v1/insights/alerts").json()["items"][0]["code"]
        == "UNUSUAL_VOLUME"
    )


def test_models_are_operator_controlled(env, monkeypatch):
    monkeypatch.setenv(
        "AGENTGATE_MODELS",
        '{"other":{"url":"http://127.0.0.1:8181/v1","name":"second"}}',
    )
    assert planner.choices()[-1] == {"id": "other", "local": True}
    assert "8181" not in env.staff.get("/v1/state").text

    def send(profile):
        return env.staff.post(
            "/v1/requests",
            headers={"Idempotency-Key": secrets.token_hex(16)},
            json={
                "assignment": env.ref,
                "agent": env.agent,
                "task": "sipariş durumu",
                "profile": profile,
            },
        )

    assert send("arbitrary").status_code == 422
    assert send("other").status_code == 200
    env.planner.assert_called_once_with("sipariş durumu", "other")


def test_daily_reports_continue_after_install_event_retention(env):
    with env.sessions() as db:
        db.query(Event).filter_by(kind="INSTALL").delete()
        generate_daily(db, day_start(now()) + 420)
        db.commit()
        assert db.query(DailyReport).count() == 7
