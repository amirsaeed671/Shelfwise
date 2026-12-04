"""Ranking metrics for graded relevance labels (0-3). Pure functions, unit-tested."""

from __future__ import annotations

import math


def dcg(gains: list[int]) -> float:
    return sum((2**g - 1) / math.log2(i + 2) for i, g in enumerate(gains))


def ndcg_at(ranked: list[str], labels: dict[str, int], k: int = 10) -> float:
    ideal = dcg(sorted(labels.values(), reverse=True)[:k])
    if ideal == 0:
        return 0.0
    return dcg([labels.get(pid, 0) for pid in ranked[:k]]) / ideal


def mrr(ranked: list[str], labels: dict[str, int], threshold: int = 2) -> float:
    for i, pid in enumerate(ranked, start=1):
        if labels.get(pid, 0) >= threshold:
            return 1.0 / i
    return 0.0


def recall_at(ranked: list[str], labels: dict[str, int], k: int = 20, threshold: int = 2) -> float:
    relevant = {pid for pid, g in labels.items() if g >= threshold}
    if not relevant:
        return 0.0
    return len(relevant & set(ranked[:k])) / len(relevant)


def unjudged_at(ranked: list[str], labels: dict[str, int], k: int = 10) -> float:
    top = ranked[:k]
    return sum(1 for pid in top if pid not in labels) / len(top) if top else 0.0


def percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = max(0, math.ceil(p / 100 * len(ordered)) - 1)
    return ordered[idx]
