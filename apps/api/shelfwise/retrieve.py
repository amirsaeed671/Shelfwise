"""Step 1 of a search: retrieve candidates.

- BM25 (Okapi, k1=1.2, b=0.75) over Postgres full-text lexemes, scored in SQL.
- Vector search with pgvector (cosine distance, HNSW index).
- Reciprocal Rank Fusion to merge the two lists.

See docs/adr/003-hybrid-rrf.md.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from shelfwise import embeddings
from shelfwise.db import connection

BM25_K1 = 1.2
BM25_B = 0.75

BM25_SQL = """
WITH q AS (
    SELECT DISTINCT lexeme AS term FROM unnest(to_tsvector('english', %(query)s))
)
SELECT po.product_id AS id, sum(po.weight) AS score
FROM q
JOIN bm25_postings po USING (term)
GROUP BY po.product_id
ORDER BY score DESC, po.product_id
LIMIT %(k)s
"""

VECTOR_SQL = """
SELECT product_id AS id, 1 - (embedding <=> %(vec)s) AS score
FROM product_embeddings
WHERE model_id = %(model_id)s
ORDER BY embedding <=> %(vec)s
LIMIT %(k)s
"""

PRODUCT_COLUMNS = """
    id, name, brand, shelf, categories, labels, allergens, ingredients, quantity,
    nutrition, nutriscore, nova, image_url
"""


@dataclass
class Ranked:
    """A ranked list of product IDs with the score each retriever gave."""

    ids: list[str]
    scores: dict[str, float] = field(default_factory=dict)
    ms: float = 0.0


def bm25(query: str, k: int = 50) -> Ranked:
    started = time.perf_counter()
    with connection() as conn:
        rows = conn.execute(BM25_SQL, {"query": query, "k": k}).fetchall()
    return Ranked(
        ids=[r["id"] for r in rows],
        scores={r["id"]: float(r["score"]) for r in rows},
        ms=(time.perf_counter() - started) * 1000,
    )


def vector(query: str, k: int = 50) -> Ranked:
    started = time.perf_counter()
    vec = embeddings.embed_query(query)
    with connection() as conn:
        # Recall over speed: the default ef_search (40) can return fewer than k rows.
        conn.execute(f"SET hnsw.ef_search = {max(40, int(k) * 2)}")
        rows = conn.execute(
            VECTOR_SQL, {"vec": vec, "k": k, "model_id": embeddings.MODEL_ID}
        ).fetchall()
    return Ranked(
        ids=[r["id"] for r in rows],
        scores={r["id"]: float(r["score"]) for r in rows},
        ms=(time.perf_counter() - started) * 1000,
    )


def rrf(lists: list[Ranked], k: int = 60, limit: int = 20) -> Ranked:
    """Reciprocal Rank Fusion: score(d) = sum over lists of 1 / (k + rank(d)), rank from 1.

    Ties are broken by best single rank, then by ID, so results are deterministic.
    """
    scores: dict[str, float] = {}
    best_rank: dict[str, int] = {}
    for ranked in lists:
        for rank, pid in enumerate(ranked.ids, start=1):
            scores[pid] = scores.get(pid, 0.0) + 1.0 / (k + rank)
            best_rank[pid] = min(best_rank.get(pid, rank), rank)
    ordered = sorted(scores, key=lambda pid: (-scores[pid], best_rank[pid], pid))[:limit]
    return Ranked(ids=ordered, scores={pid: scores[pid] for pid in ordered})


def hybrid(query: str, depth: int = 50, limit: int = 20, k: int = 60) -> Ranked:
    started = time.perf_counter()
    lexical = bm25(query, depth)
    semantic = vector(query, depth)
    fused = rrf([lexical, semantic], k=k, limit=limit)
    fused.ms = (time.perf_counter() - started) * 1000
    return fused


def fetch_products(ids: list[str]) -> dict[str, dict[str, Any]]:
    if not ids:
        return {}
    with connection() as conn:
        rows = conn.execute(
            f"SELECT {PRODUCT_COLUMNS} FROM products WHERE id = ANY(%s)", (ids,)
        ).fetchall()
    return {r["id"]: r for r in rows}
