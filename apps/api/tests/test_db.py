"""Integration tests against a loaded database. Skipped when Postgres isn't reachable."""

from __future__ import annotations

from decimal import Decimal

import psycopg
import pytest

from shelfwise import budget, querylog, retrieve
from shelfwise.config import get_settings
from shelfwise.querylog import QueryLogRow


def _db_ready() -> bool:
    try:
        with psycopg.connect(get_settings().database_url, connect_timeout=2) as conn:
            row = conn.execute("SELECT count(*) FROM product_embeddings").fetchone()
            return bool(row and row[0] > 0)
    except psycopg.Error:
        return False


pytestmark = pytest.mark.skipif(not _db_ready(), reason="needs a loaded Postgres (see README)")


def test_bm25_finds_lexical_matches() -> None:
    ranked = retrieve.bm25("green tea", 20)
    products = retrieve.fetch_products(ranked.ids[:5])
    assert len(ranked.ids) == 20
    assert all("tea" in products[i]["name"].lower() for i in ranked.ids[:5])
    assert ranked.scores[ranked.ids[0]] >= ranked.scores[ranked.ids[-1]]


def test_bm25_handles_stopwords_and_unknown_terms() -> None:
    assert retrieve.bm25("the and of", 20).ids == []
    assert retrieve.bm25("qwxzv", 20).ids == []


def test_vector_returns_k_results() -> None:
    assert len(retrieve.vector("something sweet but healthy", 50).ids) == 50


def test_hybrid_is_deterministic() -> None:
    a = retrieve.hybrid("protein bar", 50, 20)
    b = retrieve.hybrid("protein bar", 50, 20)
    assert a.ids == b.ids and len(a.ids) == 20


def test_query_log_round_trip_and_budget() -> None:
    before = budget.spent_today_usd()
    querylog.write_query_log(
        QueryLogRow(
            query="pytest probe",
            mode="rerank",
            path="rerank",
            prompt_version="rerank.v1",
            model_id="fake",
            input_tokens=10,
            output_tokens=5,
            cost_usd=Decimal("0.00001"),
            latency_ms=1,
            retrieve_ms=1,
            rerank_ms=1,
            n_results=0,
            dropped_ids=0,
            error=None,
            source="test",
        )
    )
    try:
        assert budget.spent_today_usd() - before == Decimal("0.00001")
    finally:
        from shelfwise.db import connection

        with connection() as conn:
            conn.execute("DELETE FROM query_log WHERE source = 'test'")
