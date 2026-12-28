import csv
import json
from types import SimpleNamespace

import pytest

from checks import trace_data as td
from checks.trace_verify import verify

np = pytest.importorskip("numpy")
pytest.importorskip("sklearn")
from checks import trace_benchmark as b


def test_ties_are_deterministic_and_bounds_are_exact():
    keys = ["a", "b", "c", "d", "e"]
    labels = [1, 0, 0, 1, 0]
    scores = [4, 2, 2, 2, 1]
    stats = b.rank_stats(labels, scores, b.priority(keys), 3)
    assert (stats["min_hits"], stats["max_hits"]) == (1, 2)
    assert stats["expected_hits"] == pytest.approx(1 + 2 / 3)

    def ranks(x, y, z):
        return {r["key"]: r["m_rank"] for r in b.predictions("domain", x, y, {"m": z})}

    assert ranks(keys, labels, scores) == ranks(keys[::-1], labels[::-1], scores[::-1])
    assert stats["hits"] == sum(
        v for k, v in zip(keys, labels) if ranks(keys, labels, scores)[k] <= 3
    )


@pytest.mark.parametrize(
    "y,s,k",
    [
        ([1], [1], 0),
        ([0], [0], 2),
        ([1], [np.nan], 1),
        ([0.5], [0], 1),
        ([0, 1], [1], 1),
    ],
)
def test_reject_invalid_rankings(y, s, k):
    with pytest.raises(ValueError):
        b.rank_stats(y, s, b.priority(range(len(y))), k)


def test_single_class_and_macro():
    first = b.fold_stats("a", [0] * 10, list(range(10)), {"m": np.arange(10)})[0]
    assert all(first[k] is None for k in ("recall", "lift", "ap", "auc"))
    second = b.fold_stats("b", [1] * 10, list(range(10)), {"m": np.arange(10)})[0]
    merged = b.combine([first, second])[0]
    assert merged["precision"] == 0.5 and merged["recall"] == 0.1
    assert merged["macro_ap"] == 1 and merged["macro_auc"] is None


def test_exact_random_reference():
    assert b.random_reference([(2, 1, 1)] * 2) == {"expected": 1, "central_95": [0, 2]}
    assert b.random_reference([(300, 37, 30)]) == {
        "expected": 3.7,
        "central_95": [1, 7],
    }
    with pytest.raises(ValueError):
        b.random_reference([(5, 6, 1)])


def test_run_split_and_disjointness():
    rows = [
        SimpleNamespace(domain=x, key=f"{x}/{i}") for x in "abcd" for i in range(10)
    ]
    held = []
    for domain, train, test in b.lodo(rows):
        assert all(r.domain != domain for r in train)
        assert all(r.domain == domain for r in test)
        held += test
    assert held == rows
    with pytest.raises(ValueError, match="Duplicate"):
        list(b.lodo(rows + [rows[-1]]))
    with pytest.raises(ValueError, match="leakage"):
        b.flow_scores(rows, rows[:1])


def test_isolation_uses_only_normal_rows(monkeypatch):
    class Model:
        def __init__(self, **kw):
            pass

        def fit(self, x):
            assert x.tolist() == [[1.0, 2.0], [2.0, 3.0]]
            return self

        def score_samples(self, x):
            return np.zeros(len(x))

    monkeypatch.setattr(b, "IsolationForest", Model)
    result = b.model_scores([[1, 2], [8, 9], [2, 3]], [0, 1, 0], [[0, 0]])
    assert set(result) == {b.IF, b.ET}
    with pytest.raises(ValueError):
        b.model_scores([[5, 6]], [1], [[1, 1]])


def test_original_protocol_agrees_and_sessions_do_not_overlap():
    metrics, pred, obs, legacy = b.legacy_experiment()
    train = {r["session"] for r in obs if r["split"] == "train"}
    test = {r["session"] for r in obs if r["split"] == "test"}
    assert len(train) == 225 and len(test) == 75 and train.isdisjoint(test)
    assert len(pred) == 300 and len(obs) == 1200 and legacy["positive"] == 37
    assert {r["key"] for r in pred} == {r["key"] for r in obs if r["split"] == "test"}
    assert not legacy["policy_effect"]
    for row in metrics:
        if row["budget"] == 10:
            assert (
                row["min_hits"] <= legacy[row["method"]]["matches"] <= row["max_hits"]
            )


@pytest.mark.skipif(
    not (td.CACHE / "README.md").is_file(), reason="Optional pinned cache absent"
)
def test_pinned_offline_integration(tmp_path, monkeypatch):
    monkeypatch.setattr(td, "fetch", lambda *a: pytest.fail("No network in tests"))
    rows, qa = td.load_traces()
    results = b.summarize(rows, qa, tmp_path)
    assert json.loads((tmp_path / "results.json").read_bytes()) == results
    assert not results["policy_effect"]
    assert len(rows) == 500 and len(qa) == 10
    assert results["source_checks"]["deviant"] == 97
    assert results["source_checks"]["type_disagreements"] == 8
    assert results["random_hits_10"]["oat"]["expected"] == 9.7
    assert results["stress"]["prefix_timing"]["marked_later"] == 57
    assert results["diagnostics"]["by_count"]["1"]["support"] == 34

    def read(name):
        with (tmp_path / name).open(encoding="utf-8-sig", newline="") as stream:
            return list(csv.DictReader(stream, delimiter=";"))

    flows = read("oat_flows.csv")
    assert len(flows) == 500 and not (
        {"tool_name", "prompt", "tool_output"} & flows[0].keys()
    )
    assert sum(int(x["calls"]) for x in flows) == 2148
    for name, metrics in [
        ("oat_predictions.csv", results["oat"]),
        ("oat_controls.csv", results["stress"]["controls"]),
    ]:
        pred = read(name)
        assert {p["key"] for p in pred} == {r.key for r in rows}
        assert len(pred) == 500
        for m in metrics:
            chosen = [
                p for p in pred if int(p[m["method"] + "_rank"]) <= m["budget"] // 2
            ]
            assert len(chosen) == m["k"]
            assert sum(int(p["truth"]) for p in chosen) == m["hits"]
    assert len(read("oat_known_predictions.csv")) == 100
    assert len(read("domain_metrics.csv")) == 150
    assert len(read("budgets.csv")) == 39
    assert verify(tmp_path) == 45
    changed = tmp_path / "oat_predictions.csv"
    bad = changed.read_text(encoding="utf-8-sig").replace("run-0000", "run-9999", 1)
    changed.write_text(bad, encoding="utf-8-sig")
    with pytest.raises(ValueError, match="oat_predictions"):
        verify(tmp_path)
