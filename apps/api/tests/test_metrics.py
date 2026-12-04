import math

import pytest
from metrics import mrr, ndcg_at, percentile, recall_at, unjudged_at

LABELS = {"a": 3, "b": 2, "c": 0, "d": 1}


def test_ndcg_perfect_and_worst() -> None:
    assert ndcg_at(["a", "b", "d", "c"], LABELS) == pytest.approx(1.0)
    assert ndcg_at(["x", "y"], LABELS) == 0.0
    assert ndcg_at(["a"], {}) == 0.0


def test_ndcg_known_value() -> None:
    # gains 2^rel - 1: b=3 at rank 1, a=7 at rank 2; ideal a then b then d.
    got = ndcg_at(["b", "a"], LABELS)
    dcg = 3 + 7 / math.log2(3)
    ideal = 7 + 3 / math.log2(3) + 1 / 2
    assert got == pytest.approx(dcg / ideal)


def test_mrr_uses_threshold_2() -> None:
    assert mrr(["d", "c", "b"], LABELS) == pytest.approx(1 / 3)
    assert mrr(["d", "c"], LABELS) == 0.0


def test_recall_at_20() -> None:
    assert recall_at(["a", "x"], LABELS) == 0.5
    assert recall_at([], {"a": 1}) == 0.0


def test_unjudged() -> None:
    assert unjudged_at(["a", "x", "y", "b"], LABELS) == 0.5
    assert unjudged_at([], LABELS) == 0.0


def test_percentile_nearest_rank() -> None:
    values = [float(v) for v in range(1, 101)]
    assert percentile(values, 50) == 50
    assert percentile(values, 95) == 95
    assert percentile([], 95) == 0.0
