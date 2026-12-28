"""Reproducible offline review benchmark. Never writes into a live AgentGate store."""

import argparse
import csv
import json
import platform
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path

import numpy as np
import sklearn
from sklearn.ensemble import ExtraTreesClassifier, IsolationForest
from sklearn.metrics import average_precision_score, roc_auc_score

from app.product import experiment as exp
from app.product.behavior import FEATURES, vector
from checks.trace_data import (
    CACHE,
    FIELDS,
    HORIZON,
    LOCK,
    REPO,
    REVISION,
    TOOL_FIELDS,
    load_traces,
    require,
)
from checks.trace_report import write_report

OUT = Path(".local/trace-benchmark")
BUDGETS = (10, 20, 30)
SEED = exp.SEED
IF = "isolation_forest"
ET = "extra_trees"
PROFILE = "pattern_median"
PREFIX = "prefix10_trees"
TOOLS = "tools_only_trees"
RULE = "rules"
BOOT = 2000


def model_scores(train, labels, test, *, forest=True):
    x, y, z = (
        np.asarray(train, dtype=float),
        np.asarray(labels),
        np.asarray(test, dtype=float),
    )
    require(
        x.ndim == z.ndim == 2
        and x.shape[1] == z.shape[1]
        and len(x) == len(y)
        and set(y) == {0, 1}
        and np.isfinite(x).all()
        and np.isfinite(z).all(),
        "Invalid learning matrices",
    )
    et = ExtraTreesClassifier(
        n_estimators=160,
        min_samples_leaf=4,
        class_weight="balanced",
        random_state=SEED,
        n_jobs=1,
    )
    result = {ET: et.fit(x, y).predict_proba(z)[:, 1]}
    if forest:
        iso = IsolationForest(n_estimators=120, random_state=SEED, n_jobs=1)
        result[IF] = -iso.fit(x[y == 0]).score_samples(z)
    return result


def flow_scores(train, test):
    """No IDs, run labels, event flags, failure fields or text as ML features."""
    require({r.key for r in train}.isdisjoint(r.key for r in test), "Run leakage")
    y = [r.label for r in train]

    def predict(column, forest=False):
        return model_scores(
            [column(r) for r in train], y, [column(r) for r in test], forest=forest
        )

    scores = predict(lambda r: r.features, True)
    scores[TOOLS] = predict(lambda r: r.features[: len(TOOL_FIELDS)])[ET]
    scores[PREFIX] = predict(lambda r: r.early)[ET]
    # Additional comparator with known workflow family, normal training runs only.
    groups = defaultdict(list)
    for r in train:
        if r.label == 0:
            groups[r.pattern].append(r.features)
    centers = {key: np.median(v, axis=0) for key, v in groups.items()}
    default = np.median([r.features for r in train if not r.label], axis=0)

    def distance(r):
        center = centers.get(r.pattern, default)
        return float(np.sum(np.abs(r.features - center) / np.maximum(1, center)))

    scores[PROFILE] = np.asarray([distance(r) for r in test])
    return scores


def priority(keys):
    # An outcome-independent tie order shared across methods, not chronological.
    return np.asarray([sha256(f"{SEED}/{key}".encode()).hexdigest() for key in keys])


def rank_stats(y, scores, tie, k):
    """Exact top K plus possible and expected hits under alternate tie orders."""
    y = np.asarray(y)
    require(y.ndim == 1 and set(y) <= {0, 1}, "Nonbinary labels")
    scores = np.asarray(scores, dtype=float)
    n = len(y)
    require(
        0 < k <= n
        and scores.shape == y.shape
        and len(tie) == n
        and np.isfinite(scores).all(),
        "Invalid scores or budget",
    )
    order = np.lexsort((tie, -scores))
    threshold = scores[order[k - 1]]
    above, at = scores > threshold, scores == threshold
    slots = k - int(above.sum())
    tied = int(at.sum())
    true_tied = int(y[at].sum())
    fixed = int(y[above].sum())
    hits = int(y[order[:k]].sum())
    return {
        "n": n,
        "positive": int(y.sum()),
        "k": k,
        "hits": hits,
        "missed": int(y.sum()) - hits,
        "unnecessary": k - hits,
        "min_hits": fixed + max(0, slots - (tied - true_tied)),
        "max_hits": fixed + min(slots, true_tied),
        "tied_at_cut": tied,
        "expected_hits": fixed + slots * true_tied / tied,
        "random_hits": k * float(y.mean()),
    }


def rates(s):
    k, positive = s["k"], s["positive"]
    return dict(
        **s,
        precision=s["hits"] / k,
        recall=s["hits"] / positive if positive else None,
        lift=s["hits"] / s["random_hits"] if s["random_hits"] else None,
        tie_adjusted_precision=s["expected_hits"] / k,
    )


def fold_stats(name, y, keys, models):
    y = np.asarray(y)
    require(
        y.ndim == 1
        and len(y) > 0
        and len(keys) == len(y) == len(set(keys))
        and set(y) <= {0, 1},
        "Invalid test labels or IDs",
    )
    tie = priority(keys)
    metrics = []
    for model, scores in models.items():
        scores = np.asarray(scores, dtype=float)
        ap = float(average_precision_score(y, scores)) if y.sum() else None
        auc = float(roc_auc_score(y, scores)) if len(set(y)) == 2 else None
        for budget in BUDGETS:
            k = max(1, round(len(y) * budget / 100))
            stats = rates(rank_stats(y, scores, tie, k))
            metrics.append(
                dict(fold=name, method=model, budget=budget, ap=ap, auc=auc, **stats)
            )
    return metrics


def combine(folds):
    by = defaultdict(list)
    for row in folds:
        by[(row["method"], row["budget"])].append(row)
    output = []
    for (method, budget), records in by.items():
        counts = {
            key: sum(r[key] for r in records)
            for key in (
                "n",
                "positive",
                "k",
                "hits",
                "missed",
                "unnecessary",
                "min_hits",
                "max_hits",
                "expected_hits",
                "random_hits",
            )
        }

        def macro(key, records=records):
            valid = [r[key] for r in records if r[key] is not None]
            return sum(valid) / len(valid) if valid else None

        output.append(
            dict(
                method=method,
                budget=budget,
                macro_ap=macro("ap"),
                macro_auc=macro("auc"),
                **rates(counts),
            )
        )
    return output


def predictions(fold, keys, labels, models):
    tie = priority(keys)
    ranks = {}
    for name, values in models.items():
        ranks[name] = np.argsort(np.lexsort((tie, -np.asarray(values)))) + 1
    return [
        dict(
            fold=fold,
            key=key,
            truth=int(labels[i]),
            **{f"{m}_score": float(scores[i]) for m, scores in models.items()},
            **{f"{m}_rank": int(rank[i]) for m, rank in ranks.items()},
        )
        for i, key in enumerate(keys)
    ]


def lodo(rows):
    require(len({r.key for r in rows}) == len(rows), "Duplicate run keys")
    for domain in sorted({r.domain for r in rows}):
        train = [r for r in rows if r.domain != domain]
        test = [r for r in rows if r.domain == domain]
        yield domain, train, test


def flow_experiment(rows, splits):
    metrics, results, partitions = [], [], []
    for name, train, test in splits:
        keys = [r.key for r in test]
        y = [r.label for r in test]
        scores = flow_scores(train, test)
        metrics += fold_stats(name, y, keys, scores)
        results += predictions(name, keys, y, scores)
        seen_vectors = {t.features for t in train}
        partitions.append(
            {
                "fold": name,
                "train": len(train),
                "normal": sum(r.label == 0 for r in train),
                "test": len(test),
                "positive": sum(y),
                "shared_vectors": sum(r.features in seen_vectors for r in test),
            }
        )
    require(
        len(results) == len(rows)
        and {p["key"] for p in results} == {r.key for r in rows},
        "Each run must be scored exactly once",
    )
    return metrics, results, partitions


def legacy_experiment():
    rows = exp.synthetic()
    normal, test = exp.partition(rows)
    held = {r.session for r in test}
    boundary = min(r.created for r in test)
    train = [r for r in rows if r.created < boundary and r.session not in held]
    require([r for r in train if r.label == "EXPECTED"] == normal, "Training mismatch")

    def xy(data):
        return [vector(r.inputs) for r in data], [
            int(r.label == "REVIEW") for r in data
        ]

    x, y = xy(train)
    z, target = xy(test)
    scores = model_scores(x, y, z)
    scores[RULE] = np.asarray(
        [
            max(
                r.inputs["distinct_600"] / 18,
                r.inputs["calls_600"] / 60,
                r.inputs["denied_600"] / 3 if r.inputs["calls_600"] >= 5 else 0,
            )
            for r in test
        ]
    )
    keys = [r.key for r in test]
    # Reproduce the original stable sort as a separate regression check.
    legacy, _ = exp.evaluate(rows, "synthetic")
    for m, s in scores.items():
        require(
            rank_stats(target, s, np.arange(len(test)), legacy["capacity"])["hits"]
            == legacy[m]["matches"],
            "Existing benchmark changed",
        )
    data = [
        dict(
            key=r.key,
            session=r.session,
            split="test" if r.session in held else "train",
            label=r.label,
            **{k: r.inputs[k] for k in FEATURES},
        )
        for r in rows
    ]
    return (
        fold_stats("agentgate", target, keys, scores),
        predictions("agentgate", keys, target, scores),
        data,
        legacy,
    )


def bootstrap(local, local_data, oof, seed=SEED, count=BOOT):
    """Paired fixed-model sensitivity intervals; no retraining or iid-event assumption."""
    random = np.random.default_rng(seed)
    sessions = {r["key"]: r["session"] for r in local_data}
    groups = defaultdict(list)
    for i, row in enumerate(local):
        groups[sessions[row["key"]]].append(i)
    idx = np.asarray(list(groups.values()))
    sampled = idx[random.integers(0, len(idx), size=(count, len(idx)))].reshape(
        count, -1
    )
    y = np.array([x["truth"] for x in local])[sampled]
    output = {}

    def summarize(methods):
        def band(v):
            lo, hi = np.quantile(v, [0.025, 0.975])
            return [round(float(lo), 5), round(float(hi), 5)]

        return {key: band(value) for key, value in methods.items()}

    local_p = {}
    for m in (RULE, IF, ET):
        ranks = np.array([r[m + "_rank"] for r in local])[sampled]
        ix = np.argsort(ranks, axis=1)[:, : len(local) // 10]
        local_p[m] = np.take_along_axis(y, ix, axis=1).mean(axis=1)
    local_p["et_minus_rules"] = local_p[ET] - local_p[RULE]
    output["agentgate"] = summarize(local_p)
    by = defaultdict(list)
    for r in oof:
        by[r["fold"]].append(r)
    draw = random.integers(0, len(by), size=(count, len(by)))
    external_p = {}
    for m in (IF, ET, PROFILE, TOOLS, PREFIX):
        per = np.array(
            [
                sum(r["truth"] for r in group if r[m + "_rank"] <= len(group) // 10)
                / (len(group) // 10)
                for group in by.values()
            ]
        )
        external_p[m] = per[draw].mean(axis=1)
    external_p["et_minus_tools"] = external_p[ET] - external_p[TOOLS]
    external_p["et_minus_profile"] = external_p[ET] - external_p[PROFILE]
    output["oat"] = summarize(external_p)
    return output


def diagnostics(rows, pred):
    def overlap(field):
        groups = defaultdict(Counter)
        for r in rows:
            groups[getattr(r, field)][r.label] += 1
        return {
            "unique": len(groups),
            "mixed": sum(len(v) > 1 for v in groups.values()),
            "rows_mixed": sum(sum(v.values()) for v in groups.values() if len(v) > 1),
        }

    typ = defaultdict(Counter)
    counts = defaultdict(Counter)
    lookup = {r["key"]: r for r in pred}
    for r in rows:
        if r.label:
            record = counts[str(r.deviation_count)]
            record["support"] += 1
            record["hits"] += int(lookup[r.key][ET + "_rank"] <= 5)
        for k in r.kinds:
            typ[k]["support"] += 1
            for m in (IF, ET, PROFILE, TOOLS, PREFIX):
                typ[k][m] += int(lookup[r.key][m + "_rank"] <= 5)
    return {
        "full": overlap("features"),
        "early": overlap("early"),
        "by_type": dict(typ),
        "by_count": dict(counts),
    }


def write_csv(path, rows):
    require(len(rows) > 0, "Empty export")
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]), delimiter=";")
        writer.writeheader()
        writer.writerows(rows)


def summarize(rows, audit, output):
    metrics, oat, parts = flow_experiment(rows, lodo(rows))
    local_metrics, local, local_data, legacy = legacy_experiment()
    transfer_test = [r for r in rows if int(r.run.split("-")[-1]) >= 40]
    transfer_train = [r for r in rows if int(r.run.split("-")[-1]) < 40]
    require(
        len(transfer_test) == 100 and len(transfer_train) == 400,
        "Run-ID split mismatch",
    )
    known_metrics, known, split = flow_experiment(
        transfer_test, [("known_domains", transfer_train, transfer_test)]
    )
    info = diagnostics(rows, oat)
    stress, controls = stress_tests(rows, oat)
    random_hits = {
        "agentgate": random_reference(
            [(len(local), legacy["positive"], legacy["capacity"])]
        ),
        "oat": random_reference(
            [(x["test"], x["positive"], x["test"] // 10) for x in parts]
        ),
    }
    report = {
        "protocol": "agentgate-oat-v1",
        "stress": stress,
        "random_hits_10": random_hits,
        "policy_effect": False,
        "source": {
            "dataset": REPO,
            "revision": REVISION,
            "license": "MIT",
            "lock_sha256": sha256(
                LOCK.read_bytes().replace(b"\r\n", b"\n")
            ).hexdigest(),
        },
        "versions": {
            "python": platform.python_version(),
            "sklearn": sklearn.__version__,
            "numpy": np.__version__,
        },
        "config": {
            "seed": SEED,
            "bootstrap_replicates": BOOT,
            "budgets": list(BUDGETS),
            "prefix_length": HORIZON,
            "local_features": list(FEATURES),
            "flow_features": list(FIELDS),
        },
        "source_checks": dict(sum((Counter(v) for v in audit.values()), Counter())),
        "distribution": dict(Counter(r.pattern for r in rows)),
        "local_reference": legacy,
        "agentgate": combine(local_metrics),
        "oat": combine(metrics),
        "known_domains": combine(known_metrics),
        "splits": parts + split,
        "quality": audit,
        "diagnostics": info,
        "bootstrap_precision": bootstrap(local, local_data, oat),
    }
    output.mkdir(exist_ok=True, parents=True)
    sanitized = [
        dict(
            key=r.key,
            domain=r.domain,
            pattern=r.pattern,
            nonconformant=r.label,
            deviation_count=r.deviation_count,
            deviation_types="|".join(r.kinds),
            events=r.event_count,
            first_flag=r.first_flag,
            **dict(zip(FIELDS, r.features)),
            **dict(zip(("early_" + x for x in FIELDS), r.early)),
        )
        for r in rows
    ]
    write_csv(output / "oat_controls.csv", controls)
    write_csv(output / "oat_flows.csv", sanitized)
    write_csv(output / "oat_predictions.csv", oat)
    write_csv(output / "oat_known_predictions.csv", known)
    write_csv(output / "agentgate_observations.csv", local_data)
    write_csv(output / "agentgate_predictions.csv", local)
    write_csv(output / "domain_metrics.csv", metrics)
    write_csv(
        output / "domain_quality.csv", [dict(domain=k, **v) for k, v in audit.items()]
    )
    write_csv(
        output / "by_type.csv",
        [dict(deviation=k, **v) for k, v in sorted(info["by_type"].items())],
    )
    write_csv(
        output / "budgets.csv",
        [
            dict(source=k, **r)
            for k in ("agentgate", "oat", "known_domains")
            for r in report[k]
        ],
    )
    (output / "results.json").write_text(
        json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    write_report(output, report, metrics)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--download", action="store_true", help="Fetch missing pinned files once"
    )
    parser.add_argument("--cache", type=Path, default=CACHE)
    parser.add_argument("--output", type=Path, default=OUT)
    parser.add_argument("--validate-only", action="store_true")
    opts = parser.parse_args()
    rows, checks = load_traces(opts.cache, opts.download)
    print(
        "Verified",
        len(rows),
        "runs in",
        len(checks),
        "domains. Offline evaluation only.",
        flush=True,
    )
    if opts.validate_only:
        return
    report = summarize(rows, checks, opts.output)
    for key in ("agentgate", "oat", "known_domains"):
        print(key, "/ top 10%")
        for m in report[key]:
            if m["budget"] == 10:
                print(
                    f"  {m['method']:21} {m['hits']:2}/{m['k']:<2}  "
                    f"P={m['precision']:.1%}  R={m['recall']:.1%}  lift={m['lift']:.2f}"
                )
    print("Output:", opts.output.resolve())


def stress_tests(rows, oat):
    """Keep the same five slots per domain when the whole workflow family is unseen."""
    methods = ("unseen_pattern", "compact_trees")
    lookup = {x["key"]: x for x in oat}
    held_scores = {}
    groups = sorted({r.pattern for r in rows})
    for group in groups:
        train = [r for r in rows if r.pattern != group]
        test = [r for r in rows if r.pattern == group]
        require(
            {r.domain for r in train}.isdisjoint(r.domain for r in test),
            "Domains must belong to a single workflow family",
        )
        scores = model_scores(
            [r.features for r in train],
            [r.label for r in train],
            [r.features for r in test],
            forest=False,
        )[ET]
        held_scores.update((r.key, s) for r, s in zip(test, scores, strict=True))
    extra, stats = [], []
    for domain, train, test in lodo(rows):

        def compact(r):
            return r.features[:2] + r.features[4:]

        keys = [r.key for r in test]
        labels = [r.label for r in test]
        reduced = model_scores(
            [compact(r) for r in train],
            [r.label for r in train],
            [compact(r) for r in test],
            forest=False,
        )[ET]
        scores = {methods[0]: [held_scores[key] for key in keys], methods[1]: reduced}
        extra += predictions(domain, keys, labels, scores)
        stats += fold_stats(domain, labels, keys, scores)
    when = Counter()
    for r in rows:
        if r.label:
            phase = "already_marked" if r.first_flag <= HORIZON else "marked_later"
            when[phase] += 1
            when[phase + "_hits"] += int(lookup[r.key][PREFIX + "_rank"] <= 5)
    return {
        "controls": combine(stats),
        "prefix_timing": dict(when),
        "peak_equals_total": sum(r.features[0] == r.features[3] for r in rows),
    }, extra


def random_reference(positives):
    """Exact distribution of hits in independent simple random samples per group."""
    from math import comb

    prob = np.ones(1)
    for n, yes, k in positives:
        require(0 <= yes <= n and 0 < k <= n, "Invalid control sample")
        pmf = [comb(yes, i) * comb(n - yes, k - i) / comb(n, k) for i in range(k + 1)]
        prob = np.convolve(prob, pmf)
    cdf = prob.cumsum()
    return {
        "expected": round(float(prob @ np.arange(len(prob))), 6),
        "central_95": [int(cdf.searchsorted(p)) for p in (0.025, 0.975)],
    }


if __name__ == "__main__":
    main()
