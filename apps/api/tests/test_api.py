"""HTTP layer: validation, rate limiting, response shape. No database or model."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from shelfwise import main
from shelfwise.config import get_settings
from shelfwise.guard import RateLimiter
from shelfwise.search import Mode, SearchOutcome


class StubService:
    def __init__(self) -> None:
        self.queries: list[str] = []

    async def search(self, query: str, mode: Mode, source: str = "web") -> SearchOutcome:
        self.queries.append(query)
        return SearchOutcome(
            query=query,
            mode=mode,
            path="fallback-timeout",
            results=[],
            latency_ms=12.0,
            retrieve_ms=10.0,
        )


@pytest.fixture
def client() -> Any:
    app = main.app
    app.state.settings = get_settings()
    app.state.service = StubService()
    app.state.limiter = RateLimiter(per_minute=3)
    return TestClient(app)  # not used as a context manager: lifespan (DB, model) is skipped


def test_search_returns_fallback_flag(client: TestClient) -> None:
    res = client.post("/search", json={"query": "  vegan  bar ", "mode": "rerank"})
    assert res.status_code == 200
    body = res.json()
    assert body["fallback"] is True and body["path"] == "fallback-timeout"
    assert client.app.state.service.queries == ["vegan bar"]  # type: ignore[attr-defined]


def test_invalid_query_is_422(client: TestClient) -> None:
    res = client.post("/search", json={"query": "<script>x</script>"})
    assert res.status_code == 422


def test_unknown_mode_is_422(client: TestClient) -> None:
    assert client.post("/search", json={"query": "tea", "mode": "gpt"}).status_code == 422


def test_rate_limit_is_429_with_retry_after(client: TestClient) -> None:
    for _ in range(3):
        assert client.post("/search", json={"query": "tea"}).status_code == 200
    res = client.post("/search", json={"query": "tea"})
    assert res.status_code == 429
    assert int(res.headers["Retry-After"]) >= 1


def test_forwarded_for_is_ignored_unless_trusted(client: TestClient) -> None:
    for i in range(3):
        client.post("/search", json={"query": "tea"}, headers={"X-Forwarded-For": f"1.1.1.{i}"})
    res = client.post("/search", json={"query": "tea"}, headers={"X-Forwarded-For": "9.9.9.9"})
    assert res.status_code == 429  # spoofed header does not dodge the limit
