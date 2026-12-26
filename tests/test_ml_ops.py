"""Tests for the ML anomaly status/evaluation API and live MONITOR escalation."""

from types import SimpleNamespace

import pytest
from test_workspace import env as env

from app.product.ml_ops import live_scorer
from app.product.store import MlSetting, now


class _FakeModel:
    def __init__(self, score: float):
        self._score = score

    def score_samples(self, _rows):
        # score_samples returns negative anomaly scores; live_scorer negates it.
        return [-self._score]


def _base_features():
    return {
        "calls_60": 1,
        "calls_600": 1,
        "distinct_600": 1,
        "denied_600": 0,
        "errors_600": 0,
        "session_calls": 1,
    }


def test_ml_status_role_permissions(env):
    assert env.staff.get("/v1/ml/status").status_code == 403
    reviewer = env.create("rev_ml", "reviewer")[1]
    auditor = env.create("aud_ml", "auditor")[1]
    for client in (env.admin, reviewer, auditor):
        res = client.get("/v1/ml/status")
        assert res.status_code == 200, res.text
        data = res.json()
        assert data["min_required"] == 100
        assert "monitor_enabled" in data
        assert "top_shadow" in data


def test_ml_evaluate_synthetic_and_guards(env):
    pytest.importorskip("sklearn")
    assert env.staff.post("/v1/ml/evaluate", json={"source": "synthetic"}).status_code == 403

    # Synthetic shadow scoring is forbidden.
    bad = env.admin.post(
        "/v1/ml/evaluate", json={"source": "synthetic", "shadow": True}
    )
    assert bad.status_code == 422

    # Reviewed training requires at least 100 labeled jobs.
    too_few = env.admin.post("/v1/ml/evaluate", json={"source": "reviewed"})
    assert too_few.status_code == 422

    # Synthetic benchmark succeeds and persists last_report.
    ok = env.admin.post(
        "/v1/ml/evaluate", json={"source": "synthetic", "shadow": False}
    )
    assert ok.status_code == 200, ok.text
    report = ok.json()
    assert report["source"] == "synthetic"
    assert "isolation_forest" in report
    status = env.admin.get("/v1/ml/status").json()
    assert status["last_report"]["source"] == "synthetic"


def test_ml_settings_and_live_monitor_escalation(env):
    assert env.staff.post(
        "/v1/ml/settings", json={"monitor_enabled": True, "threshold": 0.6}
    ).status_code == 403

    saved = env.admin.post(
        "/v1/ml/settings", json={"monitor_enabled": True, "threshold": 0.6}
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["monitor_enabled"] is True
    assert saved.json()["threshold"] == 0.6

    fake_app = SimpleNamespace(state=SimpleNamespace(ml_model=_FakeModel(0.75)))
    with env.sessions() as db:
        # Above threshold -> escalates ALLOW to MONITOR (never BLOCK).
        escalated = live_scorer(fake_app, db, _base_features())
        assert escalated["intervention"] == "MONITOR"
        assert escalated["risk_level"] == "MEDIUM"
        assert escalated["risk_score"] >= 45

        # Below threshold -> stays ALLOW.
        low_app = SimpleNamespace(state=SimpleNamespace(ml_model=_FakeModel(0.3)))
        normal = live_scorer(low_app, db, _base_features())
        assert normal["intervention"] == "ALLOW"

        # Disabled setting -> stays ALLOW even when anomaly score is high.
        setting = db.get(MlSetting, 1)
        setting.monitor_enabled = False
        setting.updated = now()
        db.commit()
        disabled = live_scorer(fake_app, db, _base_features())
        assert disabled["intervention"] == "ALLOW"


def test_ml_status_distinguishes_enabled_vs_loaded_and_zero_positive_calibration(env):
    env.admin.post(
        "/v1/ml/settings", json={"monitor_enabled": True, "threshold": 0.6}
    )
    # Fresh app has ml_model=None -> enabled setting is NOT yet actively scoring!
    status = env.admin.get("/v1/ml/status").json()
    assert status["monitor_enabled"] is True
    assert status["model_loaded"] is False
    assert status["live_scoring_active"] is False

    pytest.importorskip("sklearn")
    from unittest.mock import patch

    from app.product import experiment

    all_expected = [
        experiment.Observation(
            str(i),
            f"s-{i // 4}",
            i,
            {
                "calls_60": 1,
                "calls_600": 2,
                "distinct_600": 1,
                "denied_600": 0,
                "errors_600": 0,
                "session_calls": 1,
            },
            "EXPECTED",
        )
        for i in range(120)
    ]
    with patch.object(experiment, "synthetic", return_value=all_expected):
        cal = env.admin.post("/v1/ml/calibrate", json={"source": "synthetic"})
    assert cal.status_code == 200, cal.text
    assert cal.json()["positives"] == 0
    assert cal.json()["recommended"] is None
    assert status["startup_warning"]


def test_ml_model_warm_reloads_on_lifespan_startup(env):
    pytest.importorskip("sklearn")
    from fastapi.testclient import TestClient

    from app.product import experiment
    from app.product.main import create_app
    from app.product.source import Orders
    from app.product.store import Job, now, uid

    env.admin.post(
        "/v1/ml/settings", json={"monitor_enabled": True, "threshold": 0.6}
    )
    # Seed 120 reviewed jobs across past sessions so startup reload can fit a real model.
    from app.product.store import User

    t = now() - 200
    with env.sessions() as db:
        owner_id = db.query(User.id).filter_by(role="support").first()[0]
        for i, obs in enumerate(experiment.synthetic(120)):
            db.add(
                Job(
                    id=uid(),
                    user=owner_id,
                    agent=env.agent,
                    generation=1,
                    session=obs.session,
                    request_key=f"ml-seed-{i}",
                    signature=f"sig-{i}",
                    assignment=uid(),
                    target="t",
                    created=t + i,
                    policy=1,
                    decision="ALLOW",
                    code="PERMITTED",
                    stage="SUCCESS",
                    features=obs.inputs,
                    label=obs.label,
                )
            )
        db.commit()

    restarted = create_app(env.sessions, Orders(env.app.state.source.store, {}))
    with TestClient(restarted) as tc:
        assert restarted.state.ml_model is not None
        assert tc.get("/health", headers={"Host": "127.0.0.1:8765"}).status_code == 200

    # Enabling monitor_enabled on a live running app loads the model immediately without restart.
    env.app.state.ml_model = None
    env.admin.post("/v1/ml/settings", json={"monitor_enabled": False, "threshold": 0.6})
    enabled = env.admin.post(
        "/v1/ml/settings", json={"monitor_enabled": True, "threshold": 0.6}
    )
    assert enabled.status_code == 200, enabled.text
    assert enabled.json()["model_loaded"] is True
    assert enabled.json()["live_scoring_active"] is True

    # A second worker has a separate model cache. It must pick up activation
    # and retraining even when two settings updates share the same second.
    from test_workspace import BASE

    peer = create_app(env.sessions, Orders(env.app.state.source.store, {}))
    other = TestClient(peer, base_url=BASE, cookies=env.admin.cookies)
    assert other.get("/v1/ml/status").json()["live_scoring_active"]
    previous = peer.state.ml_model
    assert other.get("/v1/ml/status").json()["model_loaded"]
    assert peer.state.ml_model is previous
    off = env.admin.post(
        "/v1/ml/settings", json={"monitor_enabled": False, "threshold": 0.6}
    )
    assert not off.json()["live_scoring_active"]
    assert not other.get("/v1/ml/status").json()["live_scoring_active"]
    env.admin.post("/v1/ml/settings", json={"monitor_enabled": True, "threshold": 0.6})
    with env.sessions() as db:
        live_scorer(peer, db, _base_features())
    assert peer.state.ml_model is not None and peer.state.ml_model is not previous
    previous = peer.state.ml_model
    auditor = env.create("qa-auditor", "auditor")[1]
    with env.sessions() as db:
        job_id = db.query(Job.id).filter_by(label="EXPECTED").first()[0]
    changed = auditor.post(f"/v1/requests/{job_id}/label", json={"label": "UNSURE"})
    assert changed.status_code == 200
    assert other.get("/v1/ml/status").json()["live_scoring_active"]
    assert peer.state.ml_model is not previous
    assert env.admin.get("/v1/ml/status").json()["live_scoring_active"]
    assert env.app.state.ml_revision == peer.state.ml_revision
    other.close()
