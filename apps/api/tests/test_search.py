"""The search pipeline's fallback paths, with the database and model replaced by fakes."""

from __future__ import annotations

import asyncio
from decimal import Decimal
from typing import Any

import pytest

from shelfwise import budget, costs, retrieve, search
from shelfwise.config import Settings
from shelfwise.prompts import PromptConfig
from shelfwise.querylog import QueryLogRow
from shelfwise.rerank import FakeReranker, Reranker, RerankResult, build_user_message
from shelfwise.search import Mode, SearchService


@pytest.fixture
def logged(
    monkeypatch: pytest.MonkeyPatch, catalogue: dict[str, dict[str, Any]]
) -> list[QueryLogRow]:
    rows: list[QueryLogRow] = []
    ids = list(catalogue)

    def ranked(query: str, *args: Any) -> retrieve.Ranked:
        return retrieve.Ranked(ids=list(ids), ms=1.0)

    monkeypatch.setattr(retrieve, "hybrid", ranked)
    monkeypatch.setattr(retrieve, "bm25", ranked)
    monkeypatch.setattr(retrieve, "vector", ranked)
    monkeypatch.setattr(
        retrieve, "fetch_products", lambda wanted: {i: catalogue[i] for i in wanted}
    )
    monkeypatch.setattr(budget, "spent_today_usd", lambda: Decimal(0))
    monkeypatch.setattr(search, "write_query_log", rows.append)
    return rows


class PricedFake(FakeReranker):
    """Behaves like FakeReranker but is priced like the real model, so budgets bite."""

    model_id = "claude-haiku-5-5"


def worst_case(prompt: PromptConfig, catalogue: dict[str, Any]) -> Decimal:
    chars = len(prompt.system) + len(
        build_user_message("protein bar", list(catalogue.values()), prompt)
    )
    return costs.worst_case_cost_usd("claude-haiku-5-5", chars, prompt.max_tokens)


def service(prompt: PromptConfig, reranker: Reranker | None, **settings: Any) -> SearchService:
    return SearchService(Settings(**settings), prompt, reranker)


async def test_rerank_happy_path(prompt: PromptConfig, logged: list[QueryLogRow]) -> None:
    out = await service(prompt, FakeReranker()).search("vegan protein bar", "rerank")
    assert out.path == "rerank"
    assert out.results[0].name == "Vegan protein bar"
    assert out.results[0].reason
    assert out.to_json()["fallback"] is False
    assert logged[0].path == "rerank" and logged[0].model_id == "fake"
    assert logged[0].prompt_version == "rerank.v1"


async def test_timeout_falls_back_to_hybrid_order(
    prompt: PromptConfig, logged: list[QueryLogRow], catalogue: dict[str, Any]
) -> None:
    fast = PromptConfig(**{**prompt.__dict__, "timeout_s": 0.05})
    out = await service(fast, FakeReranker(mode="timeout")).search("protein", "rerank")
    assert out.path == "fallback-timeout"
    assert out.ids == list(catalogue)
    assert all(r.reason is None for r in out.results)
    assert out.to_json()["fallback"] is True
    assert logged[0].error and "0.05" in logged[0].error


async def test_error_falls_back(prompt: PromptConfig, logged: list[QueryLogRow]) -> None:
    out = await service(prompt, FakeReranker(mode="error")).search("protein", "rerank")
    assert out.path == "fallback-error"
    assert len(out.results) == 5
    assert logged[0].path == "fallback-error"


async def test_budget_exhausted_falls_back(
    prompt: PromptConfig, logged: list[QueryLogRow], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(budget, "spent_today_usd", lambda: Decimal("0.99999"))
    calls: list[str] = []

    class Spy(FakeReranker):
        async def rerank(self, *args: Any) -> RerankResult:
            calls.append("called")
            return await super().rerank(*args)

    Spy.model_id = "claude-haiku-5-5"
    out = await service(prompt, Spy(), daily_budget_usd=1.0).search("protein", "rerank")
    assert out.path == "fallback-budget"
    assert calls == []  # the model is never called over budget


async def test_zero_budget_disables_rerank(prompt: PromptConfig, logged: list[QueryLogRow]) -> None:
    out = await service(prompt, FakeReranker(), daily_budget_usd=0).search("protein", "rerank")
    assert out.path == "fallback-budget"


async def test_no_reranker_is_fallback_disabled(
    prompt: PromptConfig, logged: list[QueryLogRow]
) -> None:
    out = await service(prompt, None).search("protein", "rerank")
    assert out.path == "fallback-disabled"


async def test_unpriced_model_is_never_called(
    prompt: PromptConfig, logged: list[QueryLogRow]
) -> None:
    class Unpriced(FakeReranker):
        model_id = "claude-unknown"

    out = await service(prompt, Unpriced()).search("protein", "rerank")
    assert out.path == "fallback-error"
    assert out.error and "no price" in out.error


async def test_baseline_modes_skip_the_model(
    prompt: PromptConfig, logged: list[QueryLogRow]
) -> None:
    svc = service(prompt, FakeReranker(mode="error"))
    modes: tuple[Mode, ...] = ("hybrid", "bm25", "vector")
    for mode in modes:
        out = await svc.search("protein", mode)
        assert out.path == mode
        assert out.cost_usd == 0


async def test_reservations_block_concurrent_overspend(
    prompt: PromptConfig, logged: list[QueryLogRow], catalogue: dict[str, Any]
) -> None:
    cap = float(worst_case(prompt, catalogue) * Decimal("2.5"))
    svc = service(prompt, PricedFake(delay_s=0.05), daily_budget_usd=cap)
    outs = await asyncio.gather(*(svc.search("protein bar", "rerank") for _ in range(5)))
    paths = [o.path for o in outs]
    # Each in-flight call reserves its worst case; only two fit under 2.5x that at once.
    assert paths.count("rerank") == 2
    assert paths.count("fallback-budget") == 3


async def test_failure_to_log_does_not_break_search(
    prompt: PromptConfig, logged: list[QueryLogRow], monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(row: QueryLogRow) -> None:
        raise RuntimeError("db down")

    monkeypatch.setattr(search, "write_query_log", boom)
    out = await service(prompt, FakeReranker()).search("protein", "rerank")
    assert out.path == "rerank"
