"""query_log writes, retention, and the aggregates behind /metrics."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from decimal import Decimal
from typing import Any

from shelfwise.db import connection


@dataclass
class QueryLogRow:
    query: str
    mode: str
    path: str
    prompt_version: str | None
    model_id: str | None
    input_tokens: int
    output_tokens: int
    cost_usd: Decimal
    latency_ms: int
    retrieve_ms: int | None
    rerank_ms: int | None
    n_results: int
    dropped_ids: int
    error: str | None
    source: str


def write_query_log(row: QueryLogRow) -> None:
    data = asdict(row)
    cols = ", ".join(data)
    params = ", ".join(f"%({c})s" for c in data)
    with connection() as conn:
        conn.execute(f"INSERT INTO query_log ({cols}) VALUES ({params})", data)


def purge_old(days: int) -> int:
    with connection() as conn:
        cur = conn.execute(
            "DELETE FROM query_log WHERE created_at < now() - make_interval(days => %s)", (days,)
        )
        return cur.rowcount


METRICS_SQL = """
WITH w AS (
    SELECT * FROM query_log
    WHERE created_at >= now() - make_interval(days => %(days)s) AND source = 'web'
)
SELECT
    count(*)                                                        AS queries,
    count(*) FILTER (WHERE path LIKE 'fallback-%%')                 AS fallbacks,
    count(*) FILTER (WHERE path = 'rerank')                         AS reranked,
    coalesce(percentile_cont(0.5) WITHIN GROUP (ORDER BY latency_ms), 0)  AS p50_ms,
    coalesce(percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms), 0) AS p95_ms,
    coalesce(percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms)
             FILTER (WHERE path = 'rerank'), 0)                     AS p95_rerank_ms,
    coalesce(percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms)
             FILTER (WHERE path <> 'rerank'), 0)                    AS p95_baseline_ms,
    coalesce(sum(cost_usd), 0)                                      AS cost_usd,
    coalesce(sum(input_tokens), 0)                                  AS input_tokens,
    coalesce(sum(output_tokens), 0)                                 AS output_tokens
FROM w
"""

DAILY_SQL = """
SELECT date_trunc('day', created_at AT TIME ZONE 'UTC')::date AS day,
       count(*) AS queries,
       count(*) FILTER (WHERE path LIKE 'fallback-%%') AS fallbacks,
       coalesce(sum(cost_usd), 0) AS cost_usd,
       coalesce(percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms), 0) AS p95_ms
FROM query_log
WHERE created_at >= now() - make_interval(days => %(days)s) AND source = 'web'
GROUP BY 1 ORDER BY 1
"""

PATHS_SQL = """
SELECT path, count(*) AS n FROM query_log
WHERE created_at >= now() - make_interval(days => %(days)s) AND source = 'web'
GROUP BY path ORDER BY n DESC
"""


def _num(v: Any) -> float:
    return float(v) if v is not None else 0.0


def metrics(days: int = 7) -> dict[str, Any]:
    with connection() as conn:
        summary = conn.execute(METRICS_SQL, {"days": days}).fetchone() or {}
        daily = conn.execute(DAILY_SQL, {"days": days}).fetchall()
        paths = conn.execute(PATHS_SQL, {"days": days}).fetchall()
    queries = int(summary.get("queries", 0))
    cost = _num(summary.get("cost_usd"))
    return {
        "window_days": days,
        "queries": queries,
        "queries_per_day": queries / days,
        "fallback_rate": (int(summary.get("fallbacks", 0)) / queries) if queries else 0.0,
        "rerank_rate": (int(summary.get("reranked", 0)) / queries) if queries else 0.0,
        "p50_ms": _num(summary.get("p50_ms")),
        "p95_ms": _num(summary.get("p95_ms")),
        "p95_rerank_ms": _num(summary.get("p95_rerank_ms")),
        "p95_baseline_ms": _num(summary.get("p95_baseline_ms")),
        "cost_usd": cost,
        "cost_per_1k_usd": (cost / queries * 1000) if queries else 0.0,
        "tokens": {
            "input": int(summary.get("input_tokens", 0)),
            "output": int(summary.get("output_tokens", 0)),
        },
        "daily": [
            {
                "day": d["day"].isoformat(),
                "queries": d["queries"],
                "fallbacks": d["fallbacks"],
                "cost_usd": _num(d["cost_usd"]),
                "p95_ms": _num(d["p95_ms"]),
            }
            for d in daily
        ],
        "paths": {p["path"]: p["n"] for p in paths},
    }
