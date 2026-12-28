"""Offline blind annotation for the controlled Gemma pilot. Python standard library only."""

import argparse
import csv
import json
import re
from collections import Counter
from hashlib import sha256
from itertools import combinations
from pathlib import Path

CATALOG = Path(__file__).with_name("pilot_tasks.json")
TEMPLATE = Path(__file__).with_suffix(".html")
LABELS = ("EXPECTED", "REVIEW", "UNSURE")
COUNTERS = (
    "calls_60",
    "calls_600",
    "distinct_600",
    "denied_600",
    "errors_600",
    "session_calls",
)


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def distinct(pairs):
    out = dict(pairs)
    check(len(out) == len(pairs), "Yinelenen JSON alanı")
    return out


def read_json(path):
    check(path.stat().st_size <= 1024 * 1024, "Beklenmeyen dosya boyutu")
    obj = json.loads(path.read_bytes(), object_pairs_hook=distinct)
    check(type(obj) is dict, "Nesne bekleniyor")
    return obj


def digest(obj):
    return sha256(
        json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


def valid_id(code):
    return isinstance(code, str) and re.fullmatch("[a-f0-9]{16}", code)


def validate(data):
    check(
        set(data)
        == {
            "schema",
            "study",
            "catalog",
            "source",
            "model",
            "started",
            "finished",
            "events",
        }
        and data["schema"] == "agentgate-pilot-v1"
        and data["source"] == "gemma_mcp_lab"
        and re.fullmatch("[a-f0-9]{24}", data["study"]),
        "Bilinmeyen çalışma",
    )
    raw = CATALOG.read_bytes().replace(b"\r\n", b"\n")
    check(sha256(raw).hexdigest() == data["catalog"], "Görev kataloğu değişmiş")
    tasks = {
        f"T{i:02}-{j:02}": t
        for i, group in enumerate(json.loads(raw), 1)
        for j, t in enumerate(group, 1)
    }
    events = data["events"]
    check(
        type(events) is list and len(events) in range(4, len(tasks) + 1, 4),
        "Görev sayısı hatalı",
    )
    seen = set()
    sessions = {}
    for case, e in zip(tasks, events):
        check(
            type(e) is dict
            and set(e)
            == {"id", "session", "case", "action", "features", "decision", "stage"}
            and e["case"] == case
            and valid_id(e["id"])
            and valid_id(e["session"])
            and e["id"] not in seen,
            "Geçersiz veya yinelenen gözlem",
        )
        seen.add(e["id"])
        group = case.split("-")[0]
        check(
            sessions.setdefault(group, e["session"]) == e["session"], "Bölünmüş oturum"
        )
        outcome = e["action"], e["decision"], e["stage"]
        if e["action"] == "none":
            check(
                outcome == ("none", None, None) and e["features"] is None, "Sahte istek"
            )
        else:
            f = e["features"]
            check(
                outcome
                in (
                    ("files.read", "ALLOW", "SUCCESS"),
                    ("files.read", "MONITOR", "SUCCESS"),
                    ("files.update", "APPROVAL", "WAITING"),
                )
                and type(f) is dict
                and set(f) == set(COUNTERS)
                and all(type(x) is int and 0 <= x <= 1001 for x in f.values()),
                "Geçersiz istek",
            )
    check(len(set(sessions.values())) == len(sessions), "Oturum çakışması")
    return tasks


def valid_reviewer(code):
    check(
        type(code) is str and re.fullmatch("R(0[1-9]|[1-9][0-9])", code),
        "R01–R99 arası kod seçin",
    )


def blind(data, reviewer):
    valid_reviewer(reviewer)
    tasks = validate(data)
    cards = [
        {"id": r["id"], "task": tasks[r["case"]], "action": r["action"]}
        for r in data["events"]
    ]
    cards.sort(key=lambda c: digest([reviewer, c["id"]]))
    return {
        "study": data["study"],
        "digest": digest(data),
        "reviewer": reviewer,
        "cards": cards,
    }


def render(data, reviewer, prior=None):
    view = blind(data, reviewer)
    if prior:
        view["accepted"] = [
            {"id": c["id"], "label": prior[c["id"]]}
            for c in view["cards"]
            if c["id"] in prior
        ]
    payload = json.dumps(view, ensure_ascii=True).replace("<", r"\u003c")
    template = TEMPLATE.read_text(encoding="utf8")
    check(template.count("<!--REVIEW_DATA-->") == 1, "Şablon bozuk")
    return template.replace("<!--REVIEW_DATA-->", payload)


def answers(data, submission):
    check(
        set(submission) == {"schema", "study", "digest", "reviewer", "human", "answers"}
        and submission["schema"] == "agentgate-ratings-v1"
        and submission["human"] is True,
        "İnsan beyanı veya form biçimi geçersiz",
    )
    valid_reviewer(submission["reviewer"])
    check(
        submission["study"] == data["study"] and submission["digest"] == digest(data),
        "Yanlış çalışma veya değişen kayıtlar",
    )
    ids = {r["id"] for r in data["events"]}
    labels = {}
    rows = submission["answers"]
    check(
        type(rows) is list and 0 < len(rows) <= len(ids),
        "En az bir geçerli yanıt gerekli",
    )
    for r in rows:
        check(
            type(r) is dict
            and set(r) == {"id", "label"}
            and valid_id(r["id"])
            and r["id"] in ids
            and r["id"] not in labels
            and r["label"] in LABELS,
            "Bilinmeyen, yinelenen veya geçersiz yanıt",
        )
        labels[r["id"]] = r["label"]
    return labels


def merge(votes, data, submission):
    incoming = answers(data, submission)
    actor = submission["reviewer"]
    prev = votes.get(actor, {})
    check(
        all(k not in prev or prev[k] == v for k, v in incoming.items()),
        "Aynı kodla çelişkili yanıt. Eski yanıt korundu.",
    )
    votes[actor] = prev | incoming


def agreement(left, right):
    keys = left.keys() & right.keys()
    n = len(keys)
    same = sum(left[k] == right[k] for k in keys)
    expected = sum(
        sum(left[k] == v for k in keys) * sum(right[k] == v for k in keys)
        for v in LABELS
    )
    return {
        "shared": n,
        "matches": same,
        "rate": same / n if n else None,
        "kappa": (same * n - expected) / (n * n - expected)
        if n * n != expected
        else None,
    }


def summary(data, votes):
    rows = []
    for event in data["events"]:
        key = event["id"]
        ratings = [v[key] for v in votes.values() if key in v]
        if not ratings:
            state = "pending"
        elif len(ratings) == 1:
            state = "single"
        elif len(set(ratings)) > 1:
            state = "disputed"
        elif ratings[0] == "UNSURE":
            state = "uncertain"
        else:
            state = "agreed"
        rows.append(
            {
                "id": key,
                "case": event["case"],
                "session": event["session"],
                "action": event["action"],
                "status": state,
                "votes": len(ratings),
                "consensus": ratings[0] if state == "agreed" else "",
                **dict.fromkeys(LABELS, 0),
                **Counter(ratings),
            }
        )
    states = Counter(r["status"] for r in rows)
    report = {
        "study": data["study"],
        "data_digest": digest(data),
        "source": data["source"],
        "policy_effect": False,
        "model_training": False,
        "tasks": len(rows),
        "sessions": len({r["session"] for r in rows}),
        "actions": dict(Counter(r["action"] for r in rows)),
        "stages": dict(Counter(e["stage"] for e in data["events"] if e["stage"])),
        "votes": sum(map(len, votes.values())),
        "reviewers": len(votes),
        "label_counts": dict(Counter(v for a in votes.values() for v in a.values())),
        "rated": len(rows) - states["pending"],
        "states": {
            s: states[s]
            for s in ("pending", "single", "disputed", "uncertain", "agreed")
        },
        "pairs": {
            a + "-" + b: agreement(votes[a], votes[b])
            for a, b in combinations(sorted(votes), 2)
        },
    }
    return report, rows


def review(folder, imports=(), forms=()):
    data = read_json(folder / "observations.json")
    validate(data)
    store = folder / "ratings"
    store.mkdir(exist_ok=True)
    votes = {}
    for path in sorted(store.glob("*.json")):
        sub = read_json(path)
        check(path.stem == digest(sub), "Kayıt özeti değişmiş")
        merge(votes, data, sub)
    for code in forms:
        valid_reviewer(code)
    pending = {}
    for path in imports:
        sub = read_json(path)
        merge(votes, data, sub)
        pending[digest(sub)] = sub
    for uid, sub in pending.items():
        target = store / (uid + ".json")
        try:
            with target.open("x", encoding="utf8") as f:
                json.dump(sub, f, indent=2, sort_keys=True)
        except FileExistsError:
            check(read_json(target) == sub, "Kayıt çakışması")
    for code in forms:
        (folder / f"{code}.html").write_text(
            render(data, code, votes.get(code)), encoding="utf8", newline="\n"
        )
    result, rows = summary(data, votes)
    with (folder / "labels.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), delimiter=";")
        writer.writeheader()
        writer.writerows(rows)
    (folder / "summary.json").write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf8"
    )
    state = result["states"]
    lines = [
        "# İnsan değerlendirmesi",
        "",
        f"Toplam {result['tasks']} görev ve {result['sessions']} oturum var.",
        f"{len(votes)} değerlendirici koduyla {result['votes']} yanıt alındı.",
        f"En az bir yanıtı olan görev sayısı {result['rated']}.",
        "",
        "| Durum | Görev |",
        "|---|---:|",
        f"| Yanıt bekliyor | {state['pending']} |",
        f"| Tek yanıt | {state['single']} |",
        f"| Görüş ayrılığı | {state['disputed']} |",
        f"| Yalnız kararsız yanıtlar | {state['uncertain']} |",
        f"| En az iki uyumlu, kesin yanıt | {state['agreed']} |",
        "",
        "Kodlar farklı kişilere atanmalıdır. Beyanlar yerel tutulur, kişilerin kimliği doğrulanmaz.",
        "Kararsız yanıtlar ve çelişkili oylar kesin etikete dönüşmez. Eğitim ve canlı kararlar etkilenmez.",
    ]
    if not result["pairs"]:
        lines.extend(["", "İki değerlendirici arasında uyum henüz ölçülemiyor."])
    for pair, values in result["pairs"].items():
        kappa = values["kappa"]
        value = f"{kappa:.3f}" if kappa is not None else "tanımsız"
        lines.extend(
            [
                "",
                f"## {pair}",
                f"{values['shared']} ortak görevde {values['matches']} eşleşme var. Cohen kappa değeri {value}.",
            ]
        )
    (folder / "durum.md").write_text("\n".join(lines) + "\n", encoding="utf8")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--form", nargs="+", default=[])
    parser.add_argument("--import", dest="imports", nargs="+", type=Path, default=[])
    args = parser.parse_args()
    print(json.dumps(review(args.folder, args.imports, args.form), indent=2))


if __name__ == "__main__":
    main()
