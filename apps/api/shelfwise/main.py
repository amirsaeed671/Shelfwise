"""FastAPI app: POST /search, GET /metrics, GET /health."""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from shelfwise import budget, embeddings, querylog
from shelfwise.config import REPO_ROOT, Settings, get_settings
from shelfwise.db import close_pool, connection
from shelfwise.guard import InvalidQueryError, RateLimiter, clean_query
from shelfwise.prompts import load_prompt
from shelfwise.rerank import AnthropicReranker, FakeReranker, OpenRouterReranker, Reranker
from shelfwise.search import Mode, SearchService

log = logging.getLogger("shelfwise")


def build_reranker(settings: Settings, model_id: str) -> Reranker | None:
    provider = settings.rerank_provider
    if provider == "off":
        return None
    if provider == "fake":
        return FakeReranker()
    if provider == "fake-timeout":
        return FakeReranker(mode="timeout")
    if provider == "fake-error":
        return FakeReranker(mode="error")
    if provider == "openrouter":
        if settings.openrouter_api_key is None:
            log.warning("OPENROUTER_API_KEY not set: every rerank request will fall back to hybrid")
            return None
        return OpenRouterReranker(
            settings.openrouter_api_key.get_secret_value(),
            model_id,
            base_url=settings.openrouter_base_url,
        )
    if settings.anthropic_api_key is None:
        log.warning("ANTHROPIC_API_KEY not set: every rerank request will fall back to hybrid")
        return None
    return AnthropicReranker(settings.anthropic_api_key.get_secret_value(), model_id)


def build_service(settings: Settings, log_queries: bool = True) -> SearchService:
    prompt = load_prompt(settings.prompt_version, settings.prompts_dir)
    return SearchService(settings, prompt, build_reranker(settings, prompt.model), log_queries)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    app.state.settings = settings
    app.state.service = build_service(settings)
    app.state.limiter = RateLimiter(settings.rate_limit_per_minute)
    embeddings.warm_up()
    purged = querylog.purge_old(settings.log_retention_days)
    if purged:
        log.info("purged %d query_log rows older than %d days", purged, settings.log_retention_days)
    yield
    close_pool()


app = FastAPI(title="Shelfwise API", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origins,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


class SearchRequest(BaseModel):
    query: str = Field(..., max_length=1000)
    mode: Mode = "rerank"


def client_key(request: Request, trust_proxy: bool) -> str:
    if trust_proxy:
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


@app.post("/search")
async def search(body: SearchRequest, request: Request) -> JSONResponse:
    settings: Settings = request.app.state.settings
    allowed, retry_after = request.app.state.limiter.allow(
        client_key(request, settings.trust_proxy_headers)
    )
    if not allowed:
        return JSONResponse(
            {"detail": "Too many searches. Try again in a minute."},
            status_code=429,
            headers={"Retry-After": str(int(retry_after) + 1)},
        )
    try:
        query = clean_query(body.query, settings.max_query_chars)
    except InvalidQueryError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    outcome = await request.app.state.service.search(query, body.mode, source="web")
    return JSONResponse(outcome.to_json())


def latest_eval_results(evals_dir: Path) -> dict[str, Any]:
    out: dict[str, Any] = {}
    baseline = evals_dir / "baseline.json"
    if baseline.exists():
        out["baseline"] = json.loads(baseline.read_text())
    results_dir = evals_dir / "results"
    latest: dict[str, dict[str, Any]] = {}
    for path in sorted(results_dir.glob("*.json")) if results_dir.exists() else []:
        data = json.loads(path.read_text())
        mode = data.get("config", {}).get("mode")
        if mode:
            latest[mode] = {"file": path.name, **data.get("summary", {}), **data.get("config", {})}
    out["latest"] = latest
    return out


@app.get("/metrics")
async def metrics(days: Annotated[int, Query(ge=1, le=30)] = 7) -> dict[str, Any]:
    data = querylog.metrics(days)
    settings = get_settings()
    data["daily_budget_usd"] = settings.daily_budget_usd
    data["spent_today_usd"] = float(budget.spent_today_usd())
    data["evals"] = latest_eval_results(REPO_ROOT / "evals")
    return data


@app.get("/health")
async def health() -> dict[str, Any]:
    with connection() as conn:
        row = conn.execute(
            "SELECT (SELECT count(*) FROM products) AS products, "
            "(SELECT count(*) FROM product_embeddings) AS embedded"
        ).fetchone()
    settings = get_settings()
    return {
        "status": "ok",
        "products": row["products"] if row else 0,
        "embedded": row["embedded"] if row else 0,
        "rerank_provider": settings.rerank_provider,
        "rerank_enabled": app.state.service.reranker is not None,
    }
