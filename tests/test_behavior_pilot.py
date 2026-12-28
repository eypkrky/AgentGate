from types import SimpleNamespace

import pytest

pytest.importorskip("mcp")
from checks import behavior_pilot as lab


def job():
    return SimpleNamespace(
        id="sensitive-id",
        agent="private-agent",
        assignment="private-grant",
        risk={"channel": "external", "tool": "files.read", "resource": "secret"},
        stage="SUCCESS",
        decision="ALLOW",
        features=dict.fromkeys(lab.FEATURES, 0) | {"text": "hidden"},
        label=None,
    )


def projection(j):
    response = {
        "request": "sensitive-id",
        "decision": j.decision,
        "stage": j.stage,
        "result": {"text": "private"},
    }
    return lab.project(j, response, "private-agent", "private-grant", j.risk["tool"])


def test_only_minimal_data():
    row = projection(job())
    assert set(row) == {"action", "decision", "stage", "features"}
    assert set(row["features"]) == set(lab.FEATURES)
    assert all(s not in str(row) for s in ["sensitive", "private", "hidden", "secret"])


@pytest.mark.parametrize("key", ["id", "agent", "assignment", "label", "stage"])
def test_inconsistent_job(key):
    j = job()
    setattr(j, key, "bad")
    with pytest.raises(RuntimeError):
        projection(j)


def test_no_execution_or_invented_features():
    j = job()
    j.risk["tool"] = lab.UPDATE
    with pytest.raises(RuntimeError):
        projection(j)
    j.decision = "APPROVAL"
    j.stage = "WAITING"
    assert projection(j)["stage"] == "WAITING"
    j.features.pop("calls_60")
    with pytest.raises(RuntimeError):
        projection(j)


def test_catalog_is_bounded():
    groups = lab.tasks()
    assert len(groups) == 8 and all(len(t) == 4 for t in groups)
    assert len({k for t in groups for k in t}) == 32
    assert len({v for t in groups for v in t.values()}) == 32
