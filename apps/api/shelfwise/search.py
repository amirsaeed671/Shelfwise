"""The search pipeline: retrieve -> (budget check) -> rerank -> fallback -> log.

Search never breaks because of the model: a timeout, an error, an unpriced model, a spent
budget, or a missing API key all serve the hybrid order instead, and the response and
query_log say which path served it.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from dataclasses import asdict, dataclass, field
from decimal import Decimal
from typing import Any, Literal

from shelfwise import budget, costs, retrieve
from shelfwise.config import Settings
from shelfwise.prompts import PromptConfig
from shelfwise.querylog import QueryLogRow, write_query_log
from shelfwise.rerank import Reranker, build_user_message

log = logging.getLogger(__name__)

Mode = Literal["rerank", "hybrid", "bm25", "vector"]
Path = Literal[
    "rerank",
    "hybrid",
    "bm25",
    "vector",
    "fallback-timeout",
    "fallback-error",
    "fallback-budget",
    "fallback-disabled",
]


@dataclass
class ResultItem:
    rank: int
    id: str
    name: str
    brand: str | None
    shelf: str
    quantity: str | None
    image_url: str | None
    labels: list[str]
    allergens: list[str]
    nutriscore: str | None
    nutrition: dict[str, float]
    reason: str | None


@dataclass
class SearchOutcome:
    query: str
    mode: Mode
    path: Path
    results: list[ResultItem]
    latency_ms: float
    retrieve_ms: float
    rerank_ms: float | None = None
    model_id: str | None = None
    prompt_version: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: Decimal = Decimal(0)
    dropped_ids: int = 0
    error: str | None = None
    timings: dict[str, float] = field(default_factory=dict)

    @property
    def ids(self) -> list[str]:
        return [r.id for r in self.results]

    def to_json(self) -> dict[str, Any]:
        data = asdict(self)
        data["cost_usd"] = float(self.cost_usd)
        data["fallback"] = self.path.startswith("fallback-")
        return data


class _Reservations:
    """Spend reserved by in-flight rerank calls in this process, so concurrent requests
    can't all pass the budget check on the same remaining headroom."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._amount = Decimal(0)

    def reserve(self, cap: float, needed: Decimal) -> budget.BudgetCheck:
        spent = budget.spent_today_usd()
        with self._lock:
            result = budget.check(cap, needed, spent_usd=spent + self._amount)
            if result.allowed:
                self._amount += needed
            return result

    def release(self, amount: Decimal) -> None:
        with self._lock:
            self._amount = max(Decimal(0), self._amount - amount)


class SearchService:
    def __init__(
        self,
        settings: Settings,
        prompt: PromptConfig,
        reranker: Reranker | None,
        log_queries: bool = True,
    ) -> None:
        self.settings = settings
        self.prompt = prompt
        self.reranker = reranker
        self.log_queries = log_queries
        self._reservations = _Reservations()

    async def search(self, query: str, mode: Mode = "rerank", source: str = "web") -> SearchOutcome:
        started = time.perf_counter()
        s = self.settings
        if mode == "bm25":
            ranked = await asyncio.to_thread(retrieve.bm25, query, s.candidates)
        elif mode == "vector":
            ranked = await asyncio.to_thread(retrieve.vector, query, s.candidates)
        else:
            ranked = await asyncio.to_thread(
                retrieve.hybrid, query, s.retrieve_depth, s.candidates, s.rrf_k
            )
        retrieve_ms = (time.perf_counter() - started) * 1000
        products = await asyncio.to_thread(retrieve.fetch_products, ranked.ids)
        candidates = [products[pid] for pid in ranked.ids if pid in products]

        outcome = SearchOutcome(
            query=query,
            mode=mode,
            path=mode if mode != "rerank" else "hybrid",
            results=[],
            latency_ms=0,
            retrieve_ms=retrieve_ms,
        )
        order = [c["id"] for c in candidates]
        reasons: dict[str, str] = {}

        if mode == "rerank" and candidates:
            order, reasons = await self._rerank(query, candidates, outcome)

        outcome.results = [
            _result_item(rank, products[pid], reasons.get(pid) or None)
            for rank, pid in enumerate(order, start=1)
        ]
        outcome.latency_ms = (time.perf_counter() - started) * 1000
        if self.log_queries:
            await asyncio.to_thread(self._log, outcome, source)
        return outcome

    async def _rerank(
        self, query: str, candidates: list[dict[str, Any]], outcome: SearchOutcome
    ) -> tuple[list[str], dict[str, str]]:
        hybrid_order = [c["id"] for c in candidates]
        prompt = self.prompt
        outcome.prompt_version = prompt.version
        outcome.model_id = prompt.model

        if self.reranker is None:
            outcome.path = "fallback-disabled"
            return hybrid_order, {}

        model_id = self.reranker.model_id
        outcome.model_id = model_id
        try:
            input_chars = len(prompt.system) + len(build_user_message(query, candidates, prompt))
            needed = costs.worst_case_cost_usd(model_id, input_chars, prompt.max_tokens)
        except costs.UnknownModelError as exc:
            outcome.path, outcome.error = "fallback-error", str(exc)
            return hybrid_order, {}

        check = await asyncio.to_thread(
            self._reservations.reserve, self.settings.daily_budget_usd, needed
        )
        if not check.allowed:
            outcome.path = "fallback-budget"
            outcome.error = f"daily budget: spent {check.spent_usd:.4f} of {check.cap_usd} USD"
            return hybrid_order, {}

        started = time.perf_counter()
        try:
            result = await asyncio.wait_for(
                self.reranker.rerank(query, candidates, prompt), timeout=prompt.timeout_s
            )
        except TimeoutError:
            outcome.path, outcome.error = "fallback-timeout", f"no answer in {prompt.timeout_s} s"
            # We may still be billed for input the provider processed: count it, conservatively.
            outcome.cost_usd = costs.cost_usd(model_id, input_chars // 3 + 1, 0)
            return hybrid_order, {}
        except Exception as exc:  # noqa: BLE001 - any model failure must fall back
            log.warning("rerank failed: %s", exc.__class__.__name__)
            outcome.path, outcome.error = "fallback-error", f"{exc.__class__.__name__}: {exc}"[:300]
            return hybrid_order, {}
        finally:
            outcome.rerank_ms = (time.perf_counter() - started) * 1000
            self._reservations.release(needed)

        outcome.path = "rerank"
        outcome.input_tokens = result.input_tokens
        outcome.output_tokens = result.output_tokens
        outcome.cost_usd = costs.cost_usd(model_id, result.input_tokens, result.output_tokens)
        outcome.dropped_ids = result.dropped_ids
        return result.ids, result.reasons

    def _log(self, outcome: SearchOutcome, source: str) -> None:
        try:
            write_query_log(
                QueryLogRow(
                    query=outcome.query,
                    mode=outcome.mode,
                    path=outcome.path,
                    prompt_version=outcome.prompt_version,
                    model_id=outcome.model_id,
                    input_tokens=outcome.input_tokens,
                    output_tokens=outcome.output_tokens,
                    cost_usd=outcome.cost_usd,
                    latency_ms=round(outcome.latency_ms),
                    retrieve_ms=round(outcome.retrieve_ms),
                    rerank_ms=round(outcome.rerank_ms) if outcome.rerank_ms is not None else None,
                    n_results=len(outcome.results),
                    dropped_ids=outcome.dropped_ids,
                    error=outcome.error,
                    source=source,
                )
            )
        except Exception:  # noqa: BLE001 - logging must never break a search
            log.exception("failed to write query_log")


def _result_item(rank: int, p: dict[str, Any], reason: str | None) -> ResultItem:
    return ResultItem(
        rank=rank,
        id=p["id"],
        name=p["name"],
        brand=p["brand"],
        shelf=p["shelf"],
        quantity=p["quantity"],
        image_url=p["image_url"],
        labels=list(p["labels"] or [])[:4],
        allergens=list(p["allergens"] or []),
        nutriscore=p["nutriscore"],
        nutrition=dict(p["nutrition"] or {}),
        reason=reason,
    )
