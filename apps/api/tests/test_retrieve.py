from shelfwise.retrieve import Ranked, rrf


def test_rrf_rewards_agreement() -> None:
    a = Ranked(ids=["x", "y", "z"])
    b = Ranked(ids=["y", "x", "w"])
    fused = rrf([a, b], k=60, limit=10)
    assert fused.ids[:2] in (["x", "y"], ["y", "x"])
    assert set(fused.ids) == {"x", "y", "z", "w"}
    # z and w each appear once at rank 3: tie broken by best rank, then ID.
    assert fused.ids[2:] == ["w", "z"]


def test_rrf_scores_match_formula() -> None:
    fused = rrf([Ranked(ids=["a", "b"]), Ranked(ids=["b"])], k=60, limit=10)
    assert fused.scores["a"] == 1 / 61
    assert fused.scores["b"] == 1 / 62 + 1 / 61
    assert fused.ids == ["b", "a"]


def test_rrf_limit_and_empty() -> None:
    assert rrf([Ranked(ids=[]), Ranked(ids=[])]).ids == []
    fused = rrf([Ranked(ids=[str(i) for i in range(50)])], limit=20)
    assert len(fused.ids) == 20
    assert fused.ids[0] == "0"


def test_rrf_is_deterministic() -> None:
    lists = [Ranked(ids=["c", "a", "b"]), Ranked(ids=["b", "c", "a"])]
    assert rrf(lists).ids == rrf(list(reversed(lists))).ids
