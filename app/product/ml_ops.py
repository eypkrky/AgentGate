"""ML anomaly evaluation API and optional live MONITOR-only escalation."""

from __future__ import annotations

import importlib.util
from time import monotonic
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy import func

from . import experiment
from .auth import Body, admin, human, session
from .behavior import baseline, vector
from .store import Job, MlSetting, audit, lock, now

router = APIRouter(prefix="/v1/ml")
VALID_LABELS = ("EXPECTED", "REVIEW", "CONFIRMED")
MIN_REVIEWED = 100


def sklearn_available() -> bool:
    return importlib.util.find_spec("sklearn") is not None


def _train_from_reviews(db):
    if not sklearn_available():
        return None, 0
    try:
        rows = experiment.reviewed(db)
        training, _ = experiment.partition(rows)
        return experiment.model_for(training), len(training)
    except (ImportError, ValueError):
        return None, 0


def _remember(state, revision, model):
    state.ml_model = model
    state.ml_revision = revision
    state.ml_retry_after = 0.0 if model is not None else monotonic() + 60


def _sync_model(state, db, setting, *, startup=False):
    """Workers refit locally on first use. Never deserialize a foreign model."""
    if setting is None or not setting.monitor_enabled:
        return None
    if not hasattr(state, "ml_model_lock"):
        return getattr(state, "ml_model", None)
    with state.ml_model_lock:
        if state.ml_revision == setting.model_revision and (
            state.ml_model is not None or monotonic() < state.ml_retry_after
        ):
            return state.ml_model
        model, count = _train_from_reviews(db)
        _remember(state, setting.model_revision, model)
        if startup and model is not None:
            audit(db, "system", "ML_MODEL_RESTORED", "ml", train=count)
        return model


def restore_model(app_state, db) -> bool:
    return _sync_model(app_state, db, _setting(db), startup=True) is not None


def _supervisor(actor=Depends(human)):
    if actor.role not in ("admin", "auditor", "reviewer"):
        raise HTTPException(403, "Denetim yetkisi gerekli.")
    return actor


def _setting(db) -> MlSetting | None:
    return db.get(MlSetting, 1)


def invalidate_review_model(db, job, new_label):
    """Called under the same installation lock and transaction as the label edit."""
    if (
        job.label != new_label
        and (job.label in VALID_LABELS or new_label in VALID_LABELS)
        and job.features
        and job.created >= now() - 30 * 86400
    ):
        setting = _setting(db)
        if setting is not None and setting.monitor_enabled:
            setting.model_revision += 1


def _ensure_setting(db) -> MlSetting:
    row = db.get(MlSetting, 1)
    if row is None:
        row = MlSetting(
            id=1, monitor_enabled=False, threshold=0.65, updated=now(), last_report=None
        )
        db.add(row)
        db.flush()
    return row


def live_scorer(app, db, features: dict) -> dict:
    """Run deterministic baseline plus optional ML MONITOR-only escalation.

    Never downgrades a decision and never automatically blocks traffic.
    """
    result = baseline(features)
    setting = _setting(db)
    model = _sync_model(app.state, db, setting)
    if model is not None and setting is not None and setting.monitor_enabled:
        try:
            score = float(-model.score_samples([vector(features)])[0])
        except Exception:
            return result
        if score >= setting.threshold and result["intervention"] == "ALLOW":
            return {
                "risk_level": "MEDIUM",
                "risk_score": max(result["risk_score"], 45),
                "intervention": "MONITOR",
            }
    return result


@router.get("/status")
def status(
    request: Request, actor=Depends(_supervisor), db=Depends(session)
):
    cutoff = now() - 30 * 86400
    label_rows = (
        db.query(Job.label, func.count())
        .filter(Job.label.in_(VALID_LABELS), Job.created >= cutoff)
        .group_by(Job.label)
        .all()
    )
    labels = {k: int(v) for k, v in label_rows}
    labeled_total = sum(labels.values())

    recent = (
        db.query(Job)
        .filter(Job.created >= cutoff, Job.risk.isnot(None))
        .order_by(Job.created.desc())
        .limit(500)
        .all()
    )
    shadow_items = []
    for job in recent:
        shadow_info = (job.risk or {}).get("shadow")
        if isinstance(shadow_info, dict) and "score" in shadow_info:
            shadow_items.append(
                {
                    "id": job.id,
                    "created": job.created,
                    "user": job.user,
                    "tool": (job.risk or {}).get("tool", "orders.get_status"),
                    "decision": job.decision,
                    "score": shadow_info["score"],
                    "version": shadow_info.get("version", experiment.VERSION),
                }
            )
    shadow_items.sort(key=lambda item: item["score"], reverse=True)
    setting = _setting(db)
    monitor_enabled = bool(setting.monitor_enabled) if setting else False
    if monitor_enabled:
        _sync_model(request.app.state, db, setting)
    model_loaded = getattr(request.app.state, "ml_model", None) is not None
    live_active = monitor_enabled and model_loaded
    startup_warning = ""
    if monitor_enabled and not model_loaded:
        startup_warning = (
            "Canlı ML izleme açık ancak bellekte yüklü model yok. "
            "En az 100 etiketli kayıtla eğitim yapılana kadar canlı skorlama pasif kalır."
        )
    return {
        "ml_available": sklearn_available(),
        "labeled_total": labeled_total,
        "min_required": MIN_REVIEWED,
        "labels": labels,
        "shadow_count": len(shadow_items),
        "top_shadow": shadow_items[:10],
        "monitor_enabled": monitor_enabled,
        "live_scoring_active": live_active,
        "startup_warning": startup_warning,
        "threshold": float(setting.threshold) if setting else 0.65,
        "model_loaded": model_loaded,
        "last_report": setting.last_report if setting else None,
    }


class EvaluateMlInput(Body):
    source: Literal["synthetic", "reviewed"] = "synthetic"
    shadow: bool = False


@router.post("/evaluate")
def evaluate_ml(
    data: EvaluateMlInput,
    request: Request,
    actor=Depends(admin),
    db=Depends(session),
):
    if data.source == "synthetic" and data.shadow:
        raise HTTPException(422, "Sentetik eğitimle gerçek işlere puan yazılamaz.")
    if not sklearn_available():
        raise HTTPException(
            503, "scikit-learn kurulu değil. requirements-ml.txt ile kurun."
        )
    lock(db)
    try:
        if data.source == "synthetic":
            report, _ = experiment.evaluate(experiment.synthetic(), "synthetic")
        else:
            rows = experiment.reviewed(db)
            report, model = experiment.evaluate(rows, "reviewed")
            if data.shadow:
                report["scored"] = experiment.shadow(
                    db, model, report, max(r.created for r in rows)
                )
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    setting = _ensure_setting(db)
    if data.source == "reviewed":
        setting.model_revision += 1
    setting.last_report = report
    setting.updated = now()
    audit(
        db,
        actor.user,
        "ML_EVALUATED",
        data.source,
        source=data.source,
        shadow=data.shadow,
        scored=report.get("scored", 0),
    )
    db.commit()
    if data.source == "reviewed":
        with request.app.state.ml_model_lock:
            _remember(request.app.state, setting.model_revision, model)
    return report


class MlSettingsInput(Body):
    monitor_enabled: bool
    threshold: float = Field(ge=0.40, le=0.95)


@router.post("/settings")
def update_settings(
    data: MlSettingsInput,
    request: Request,
    actor=Depends(admin),
    db=Depends(session),
):
    lock(db)
    setting = _ensure_setting(db)
    if data.monitor_enabled and not setting.monitor_enabled:
        setting.model_revision += 1
    setting.monitor_enabled = data.monitor_enabled
    setting.threshold = round(float(data.threshold), 4)
    setting.updated = now()
    audit(
        db,
        actor.user,
        "ML_SETTINGS_UPDATED",
        "ml",
        monitor_enabled=setting.monitor_enabled,
        threshold=setting.threshold,
    )
    db.commit()
    if setting.monitor_enabled:
        _sync_model(request.app.state, db, setting)
    model_loaded = getattr(request.app.state, "ml_model", None) is not None
    return {
        "monitor_enabled": setting.monitor_enabled,
        "threshold": setting.threshold,
        "model_loaded": model_loaded,
        "live_scoring_active": setting.monitor_enabled and model_loaded,
        "updated": setting.updated,
    }


class CalibrateMlInput(Body):
    source: Literal["synthetic", "reviewed"] = "synthetic"


@router.post("/calibrate")
def calibrate_ml(
    data: CalibrateMlInput, actor=Depends(admin), db=Depends(session)
):
    if not sklearn_available():
        raise HTTPException(
            503, "scikit-learn kurulu değil. requirements-ml.txt ile kurun."
        )
    try:
        rows = (
            experiment.synthetic()
            if data.source == "synthetic"
            else experiment.reviewed(db)
        )
        training, future = experiment.partition(rows)
        model = experiment.model_for(training)
    except ValueError as error:
        raise HTTPException(422, str(error)) from None

    scores = [float(s) for s in -model.score_samples([vector(r.inputs) for r in future])]
    positives = sum(r.label in ("REVIEW", "CONFIRMED") for r in future)
    grid = (0.45, 0.50, 0.55, 0.60, 0.65, 0.70, 0.75, 0.80)
    points = []
    for threshold in grid:
        hits = 0
        flagged = 0
        for score, obs in zip(scores, future):
            if score >= threshold:
                flagged += 1
                if obs.label in ("REVIEW", "CONFIRMED"):
                    hits += 1
        precision = (hits / flagged) if flagged else 0.0
        recall = (hits / positives) if positives else 0.0
        f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
        points.append(
            {
                "threshold": threshold,
                "flagged": flagged,
                "matches": hits,
                "false_positives": flagged - hits,
                "precision": round(precision, 3),
                "recall": round(recall, 3),
                "f1": round(f1, 3),
            }
        )
    best = (
        max(points, key=lambda p: (p["f1"], p["precision"]))
        if positives > 0
        else None
    )
    return {
        "source": data.source,
        "train": len(training),
        "test": len(future),
        "positives": positives,
        "recommended": best["threshold"] if best is not None else None,
        "points": points,
    }
