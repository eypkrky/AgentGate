"""Offline evaluation and explicit shadow scoring. No prediction enters a decision."""

import argparse
import json
import random
from dataclasses import dataclass

from .behavior import vector
from .store import Job, audit, connect, now

VERSION = "iforest-v1"
SEED = 20261224


@dataclass(frozen=True)
class Observation:
    key: str
    session: str
    created: int
    inputs: dict
    label: str


def synthetic(n=1200):
    """Independent scenarios. Busy but legitimate users overlap with unusual traffic."""
    randomizer = random.Random(SEED)
    rows = []
    for i in range(n):
        case = randomizer.choices(
            ["routine", "busy", "outage", "burst", "scattered", "unusual"],
            weights=[58, 17, 12, 5, 5, 3],
        )[0]
        calls = randomizer.randint(2, 15 if case == "routine" else 36)
        distinct = randomizer.randint(1, min(calls + 1, 10))
        recent = randomizer.randint(0, min(6, calls))
        errors = randomizer.randint(0, min(1, calls))
        denied = randomizer.randint(0, min(2, calls))
        if case == "busy":
            distinct = randomizer.randint(1, min(calls + 1, 18))
            recent = randomizer.randint(1, min(calls, 13))
        elif case == "outage":
            errors = randomizer.randint(1, calls - denied) if denied < calls else 0
        elif case == "burst":
            recent = randomizer.randint(calls // 2, calls)
            denied = randomizer.randint(0, calls // 2)
        elif case == "scattered":
            distinct = randomizer.randint(max(1, calls // 2), calls + 1)
        elif case == "unusual":
            denied = randomizer.randint(1, calls - 1)
        label = "EXPECTED" if case in ("routine", "busy", "outage") else "REVIEW"
        data = {
            "calls_60": recent,
            "calls_600": calls,
            "distinct_600": distinct,
            "denied_600": denied,
            "errors_600": min(errors, calls - denied),
            "session_calls": randomizer.randint(1, calls),
        }
        rows.append(Observation(str(i), f"session-{i // 4}", i, data, label))
    return rows


def partition(rows):
    rows = sorted(rows, key=lambda e: (e.created, e.key))
    if len(rows) < 100:
        raise ValueError("En az 100 etiketli gözlem gerekli.")
    cutoff = rows[int(len(rows) * 0.75)].created
    future = [r for r in rows if r.created >= cutoff]
    held = {r.session for r in future}
    training = [
        r
        for r in rows
        if r.created < cutoff and r.session not in held and r.label == "EXPECTED"
    ]
    if len(training) < 50 or len(future) < 20:
        raise ValueError("Zaman ve oturum ayrımı sonrası yeterli örnek kalmadı.")
    return training, future


def model_for(rows):
    from sklearn.ensemble import IsolationForest

    return IsolationForest(n_estimators=120, random_state=SEED, n_jobs=1).fit(
        [vector(r.inputs) for r in rows]
    )


def evaluate(rows, provenance):
    training, future = partition(rows)
    model = model_for(training)
    scores = -model.score_samples([vector(r.inputs) for r in future])
    capacity = max(1, round(len(future) * 0.1))
    positives = sum(r.label in ("REVIEW", "CONFIRMED") for r in future)

    def top(values):
        ranked = sorted(zip(values, future), key=lambda item: item[0], reverse=True)
        hits = sum(r.label in ("REVIEW", "CONFIRMED") for _, r in ranked[:capacity])
        return {
            "matches": hits,
            "unnecessary": capacity - hits,
            "missed": positives - hits,
            "precision": round(hits / capacity, 3),
            "recall": round(hits / positives, 3) if positives else None,
        }

    # A comparable rule-based priority for a fixed review budget.
    rule = [
        max(
            r.inputs["distinct_600"] / 18,
            r.inputs["calls_600"] / 60,
            r.inputs["denied_600"] / 3 if r.inputs["calls_600"] >= 5 else 0,
        )
        for r in future
    ]
    report = {
        "source": provenance,
        "version": VERSION,
        "seed": SEED,
        "train": len(training),
        "test": len(future),
        "positive": positives,
        "capacity": capacity,
        "rules": top(rule),
        "isolation_forest": top(scores),
        "test_sessions": len({r.session for r in future}),
        "role": "support",
        "policy_effect": False,
    }
    from sklearn.ensemble import ExtraTreesClassifier

    test_sessions = {r.session for r in future}
    cutoff = min(r.created for r in future)
    past = [
        r
        for r in rows
        if r.created < cutoff
        and r.session not in test_sessions
        and r.label in ("REVIEW", "CONFIRMED", "EXPECTED")
    ]
    labels = [int(r.label != "EXPECTED") for r in past]
    if min(sum(labels), len(labels) - sum(labels)) >= 20:
        candidate = ExtraTreesClassifier(
            n_estimators=160,
            min_samples_leaf=4,
            random_state=SEED,
            class_weight="balanced",
            n_jobs=1,
        )
        candidate.fit([vector(r.inputs) for r in past], labels)
        report["extra_trees"] = top(
            candidate.predict_proba([vector(r.inputs) for r in future])[:, 1]
        )
        report["supervised_training"] = len(past)
    return report, model


def reviewed(db):
    jobs = (
        db.query(Job)
        .filter(
            Job.label.in_(["EXPECTED", "REVIEW", "CONFIRMED"]),
            Job.created >= now() - 30 * 86400,
        )
        .order_by(Job.created.desc())
        .limit(50000)
    )
    return [
        Observation(j.id, j.session, j.created, j.features, j.label)
        for j in jobs
        if j.features
    ]


def shadow(db, model, report, cutoff):
    # Work on a bounded batch after the labeled period. No task text or raw order data.
    rows = (
        db.query(Job)
        .filter(Job.created > cutoff, Job.label.is_(None))
        .order_by(Job.created.desc())
        .limit(1000)
    )
    jobs = [j for j in rows if j.features and j.risk and not j.risk.get("shadow")]
    if not jobs:
        return 0
    scores = -model.score_samples([vector(j.features) for j in jobs])
    for job, score in zip(jobs, scores):
        job.risk = {
            **job.risk,
            "shadow": {
                "score": round(float(score), 4),
                "version": VERSION,
                "cutoff": cutoff,
                "train": report["train"],
            },
        }
    audit(db, "system", "SHADOW_EVALUATED", VERSION, size=len(jobs), cutoff=cutoff)
    db.commit()
    return len(jobs)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--source", choices=("synthetic", "reviewed"), default="synthetic"
    )
    parser.add_argument("--shadow", action="store_true")
    args = parser.parse_args()
    if args.source == "synthetic":
        if args.shadow:
            parser.error("Sentetik eğitimle gerçek işlere puan yazılamaz.")
        report, _ = evaluate(synthetic(), "synthetic")
    else:
        with connect()() as db:
            rows = reviewed(db)
            report, model = evaluate(rows, "reviewed")
            if args.shadow:
                report["scored"] = shadow(
                    db, model, report, max(r.created for r in rows)
                )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
