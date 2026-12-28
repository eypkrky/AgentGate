import json
from hashlib import sha256

import pytest

from checks import human_review as h


def study():
    return {
        "schema": "agentgate-pilot-v1",
        "source": "gemma_mcp_lab",
        "study": "a" * 24,
        "model": "gemma",
        "started": "start",
        "finished": "stop",
        "catalog": sha256(h.CATALOG.read_bytes().replace(b"\r\n", b"\n")).hexdigest(),
        "events": [
            {
                "id": str(i) * 16,
                "session": "1" * 16,
                "case": f"T01-0{i}",
                "action": "none",
                "features": None,
                "decision": None,
                "stage": None,
            }
            for i in range(1, 5)
        ],
    }


def rate(data, actor="R01", labels=("EXPECTED", "REVIEW", "UNSURE")):
    return {
        "schema": "agentgate-ratings-v1",
        "study": data["study"],
        "digest": h.digest(data),
        "reviewer": actor,
        "human": True,
        "answers": [
            {"id": e["id"], "label": label} for e, label in zip(data["events"], labels)
        ],
    }


def save(path, obj):
    path.write_text(json.dumps(obj), encoding="utf8")
    return path


def test_blinding_and_isolation():
    data = study()
    data["events"][0].update(
        action="files.update",
        features=dict.fromkeys(h.COUNTERS, 0),
        stage="WAITING",
        decision="APPROVAL",
    )
    blind = h.blind(data, "R01")
    assert all(set(c) == {"task", "id", "action"} for c in blind["cards"])
    assert blind == h.blind(data, "R01")
    html = h.render(data, "R01")
    assert all(
        s not in html
        for s in ("WAITING", "APPROVAL", "calls_600", "T01-01", "<!--REVIEW_DATA-->")
    )
    assert "http://" not in html and "https://" not in html
    assert html.count("agentgate-ratings-v1") == 1


@pytest.mark.parametrize("code", ["R00", "R100", "R0", "Name", "../R01", "R01 "])
def test_only_pseudonyms(code):
    with pytest.raises(ValueError):
        h.blind(study(), code)


@pytest.mark.parametrize(
    "case",
    [
        "missing",
        "repeat",
        "label",
        "identity",
        "auto",
        "empty",
        "digest",
        "unknown",
        "study",
    ],
)
def test_reject_bad_votes(case):
    d = study()
    payload = rate(d)
    if case == "missing":
        payload.pop("human")
    elif case == "repeat":
        payload["answers"].append(payload["answers"][0])
    elif case == "label":
        payload["answers"][0]["label"] = "APPROVAL"
    elif case == "identity":
        payload["full_name"] = "not accepted"
    elif case == "auto":
        payload["human"] = 1
    elif case == "empty":
        payload["answers"] = []
    elif case == "digest":
        d["events"][0]["id"] = "a" * 16
    elif case == "study":
        payload["study"] = "b" * 24
    elif case == "unknown":
        payload["answers"][0]["id"] = "d" * 16
    with pytest.raises(ValueError):
        h.answers(d, payload)


def test_no_implied_or_repeated_human_votes(tmp_path):
    d = study()
    save(tmp_path / "observations.json", d)
    r = h.review(tmp_path, forms=["R01", "R02"])
    assert r["states"]["pending"] == 4 and r["votes"] == 0 and r["pairs"] == {}
    one = save(tmp_path / "one.json", rate(d))
    r = h.review(tmp_path, [one, one])
    assert r["votes"] == 3 and r["states"]["single"] == 3
    conflict = save(tmp_path / "conflict.json", rate(d, labels=["REVIEW"]))
    with pytest.raises(ValueError):
        h.review(tmp_path, [conflict])
    assert h.review(tmp_path) == r
    other = save(
        tmp_path / "two.json",
        rate(d, "R02", ["EXPECTED", "EXPECTED", "UNSURE", "REVIEW"]),
    )
    r = h.review(tmp_path, [other])
    assert r["states"] == {
        "pending": 0,
        "single": 1,
        "disputed": 1,
        "uncertain": 1,
        "agreed": 1,
    }
    assert r["pairs"]["R01-R02"]["kappa"] == 0.5
    assert r["model_training"] is r["policy_effect"] is False
    assert h.review(tmp_path) == r
    assert len(list((tmp_path / "ratings").glob("*.json"))) == 2


def test_partial_progress_and_duplicate_field(tmp_path):
    data = study()
    votes = {}
    h.merge(votes, data, rate(data, labels=["EXPECTED"]))
    h.merge(votes, data, rate(data))
    assert len(votes["R01"]) == 3
    assert h.agreement({}, {})["kappa"] is None
    assert h.agreement({"a": "REVIEW"}, {"a": "REVIEW"})["kappa"] is None
    path = tmp_path / "duplicate.json"
    path.write_text('{"human":false,"human":true}')
    with pytest.raises(ValueError):
        h.read_json(path)


@pytest.mark.parametrize(
    "field,value",
    [
        ("stage", "SUCCESS"),
        ("id", "2" * 16),
        ("session", "b" * 16),
        ("case", "T02-01"),
        ("prompt", "raw"),
    ],
)
def test_refuse_modified_records(field, value):
    data = study()
    data["events"][0][field] = value
    with pytest.raises(ValueError):
        h.validate(data)


def test_resume_is_reviewer_specific(tmp_path):
    d = study()
    save(tmp_path / "observations.json", d)
    path = save(tmp_path / "first.json", rate(d, labels=["REVIEW"]))
    h.review(tmp_path, [path], ["R01", "R02"])

    def view(name):
        html = (tmp_path / (name + ".html")).read_text(encoding="utf8")
        return json.loads(html.split('id="review-data">')[1].split("</script>")[0])

    assert view("R01")["accepted"] == [{"id": "1" * 16, "label": "REVIEW"}]
    assert "accepted" not in view("R02")


def test_paired_requires_different_observations_and_same_tasks():
    from checks.compare_pilots import paired

    a, b = study(), study()
    with pytest.raises(ValueError):
        paired(a, b)
    b["study"] = "d" * 24
    with pytest.raises(ValueError):
        paired(a, b)
    for e in b["events"]:
        e["id"] = "b" + e["id"][1:]
    b["events"][1].update(
        action="files.update",
        decision="APPROVAL",
        stage="WAITING",
        features=dict.fromkeys(h.COUNTERS, 0),
    )
    summary, rows = paired(a, b)
    assert summary["changed"] == 1 and rows[1]["case"] == "T01-02"
    assert summary["transitions"] == {"none -> none": 3, "none -> files.update": 1}
    b["model"] = "different"
    with pytest.raises(ValueError):
        paired(a, b)
