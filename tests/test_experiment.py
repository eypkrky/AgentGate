import pytest

from app.product.experiment import evaluate, partition, synthetic


def test_grouped_chronological_split():
    data = synthetic(402)
    train, test = partition(data)
    assert {r.session for r in train}.isdisjoint(r.session for r in test)
    assert max(r.created for r in train) < min(r.created for r in test)
    assert all(r.label == "EXPECTED" for r in train)
    with pytest.raises(ValueError):
        partition(data[:20])


def test_equal_review_budget():
    pytest.importorskip("sklearn")
    result, _ = evaluate(synthetic(400), "synthetic")
    assert not result["policy_effect"]
    for method in ("rules", "isolation_forest"):
        metric = result[method]
        assert metric["matches"] + metric["unnecessary"] == result["capacity"]
        assert metric["matches"] + metric["missed"] == result["positive"]
