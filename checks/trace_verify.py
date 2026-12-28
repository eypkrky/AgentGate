"""Independently recount the exported results with the Python standard library."""

import argparse
import csv
import json
import math
from collections import defaultdict
from pathlib import Path


def verify(output):
    def read(name):
        with (output / f"{name}.csv").open(encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f, delimiter=";"))

    def check(condition, what):
        if not condition:
            raise ValueError(f"Trace report mismatch: {what}")

    report = json.loads((output / "results.json").read_bytes())
    check(report["policy_effect"] is False, "policy")
    flows = read("oat_flows")
    obs = read("agentgate_observations")
    local = {r["key"]: int(r["label"] == "REVIEW") for r in obs if r["split"] == "test"}
    external = {r["key"]: int(r["nonconformant"]) for r in flows}
    known = {k: v for k, v in external.items() if int(k.split("-")[-1]) >= 40}
    check(
        len(local) == 300 and len(obs) == 1200 and sum(local.values()) == 37,
        "local counts",
    )
    check(
        len(external) == len(flows) == 500 and sum(external.values()) == 97,
        "flow counts",
    )
    check(sum(int(r["events"]) for r in flows) == 17019, "event count")
    check(sum(int(r["calls"]) for r in flows) == 2148, "call count")
    total = 0
    for name, truth, metrics, folds in [
        ("agentgate_predictions", local, report["agentgate"], 1),
        ("oat_predictions", external, report["oat"], 10),
        ("oat_known_predictions", known, report["known_domains"], 1),
        ("oat_controls", external, report["stress"]["controls"], 10),
    ]:
        rows = read(name)
        check(
            len(rows) == len(truth)
            and {r["key"]: int(r["truth"]) for r in rows} == truth,
            name,
        )
        groups = defaultdict(list)
        for row in rows:
            groups[row["fold"]].append(row)
            if folds > 1:
                check(row["key"].split("/")[0] == row["fold"], "domain")
        check(len(groups) == folds, "number of folds")
        methods = {k.removesuffix("_rank") for k in rows[0] if k.endswith("_rank")}
        expected = {(m, b) for m in methods for b in (10, 20, 30)}
        check(
            len(expected) == len(metrics)
            and expected == {(m["method"], m["budget"]) for m in metrics},
            "missing results",
        )
        for m in metrics:
            method = m["method"]
            hits = slots = 0
            for group in groups.values():
                rank = method + "_rank"
                ordered = sorted(group, key=lambda r: int(r[rank]))
                check(
                    [int(r[rank]) for r in ordered] == list(range(1, len(group) + 1)),
                    rank,
                )
                values = [float(r[method + "_score"]) for r in ordered]
                check(
                    all(map(math.isfinite, values))
                    and values == sorted(values, reverse=True),
                    method,
                )
                k = len(group) * m["budget"] // 100
                hits += sum(truth[r["key"]] for r in ordered[:k])
                slots += k
            positive = sum(truth.values())
            check(
                (len(rows), slots, positive, hits, slots - hits, positive - hits)
                == tuple(
                    m[key]
                    for key in ("n", "k", "positive", "hits", "unnecessary", "missed")
                ),
                method,
            )
            check(
                hits / slots == m["precision"] and hits / positive == m["recall"],
                method,
            )
            total += 1
    check(total == 45, "incomplete benchmark")
    return total


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "output", type=Path, nargs="?", default=Path(".local/trace-benchmark")
    )
    print("Verified method/budget combinations:", verify(parser.parse_args().output))
