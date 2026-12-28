"""Compare two distinct controlled pilot runs by task, without moving any ratings."""

import argparse
import csv
import json
from collections import Counter
from pathlib import Path

from checks.human_review import check, digest, read_json, validate


def paired(before, after):
    validate(before)
    validate(after)
    check(
        before["study"] != after["study"] and digest(before) != digest(after),
        "Aynı çalışma iki kez seçildi",
    )
    check(
        before["model"] == after["model"] and before["catalog"] == after["catalog"],
        "Farklı model veya katalog",
    )
    a, b = before["events"], after["events"]
    check(
        len(a) == len(b) and {r["id"] for r in a}.isdisjoint(r["id"] for r in b),
        "Bağımsız çalıştırmalar gerekli",
    )
    rows = []
    for left, right in zip(a, b, strict=True):
        check(left["case"] == right["case"], "Görevler eşleşmiyor")
        rows.append(
            {
                "case": left["case"],
                "before": left["action"],
                "after": right["action"],
                "changed": int(left["action"] != right["action"]),
            }
        )
    results = {
        "first": digest(before),
        "second": digest(after),
        "cases": len(rows),
        "changed": sum(r["changed"] for r in rows),
        "transitions": dict(Counter(r["before"] + " -> " + r["after"] for r in rows)),
    }
    return results, rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    args = parser.parse_args()
    results, rows = paired(
        read_json(args.before / "observations.json"),
        read_json(args.after / "observations.json"),
    )
    with (args.after / "paired.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), delimiter=";")
        writer.writeheader()
        writer.writerows(rows)
    summary = json.dumps(results, indent=2, sort_keys=True)
    (args.after / "paired.json").write_text(summary + "\n", encoding="utf8")
    print(summary)


if __name__ == "__main__":
    main()
