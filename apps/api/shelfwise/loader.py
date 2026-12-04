"""Load a product snapshot into Postgres: products, BM25 index, embeddings."""

from __future__ import annotations

import hashlib
import json
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
from psycopg.types.json import Jsonb

from shelfwise import embeddings
from shelfwise.db import connection
from shelfwise.retrieve import BM25_B, BM25_K1

BM25_REBUILD_SQL = """
TRUNCATE bm25_postings, bm25_docs, bm25_terms, bm25_stats;

-- Field-weighted term frequency: a hit in the name (A) counts 3, brand/categories/labels
-- (B) count 2, ingredients (C) count 1. A simple BM25F-style weighting.
INSERT INTO bm25_postings (term, product_id, tf)
SELECT lex.lexeme, p.id,
       sum(CASE w WHEN 'A' THEN 3 WHEN 'B' THEN 2 ELSE 1 END)
FROM products p
CROSS JOIN LATERAL unnest(p.search_tsv) AS lex
CROSS JOIN LATERAL unnest(lex.weights) AS w
GROUP BY lex.lexeme, p.id;

INSERT INTO bm25_docs (product_id, len)
SELECT product_id, sum(tf) FROM bm25_postings GROUP BY product_id;

INSERT INTO bm25_stats (n_docs, avg_len, k1, b)
SELECT count(*), avg(len), %(k1)s, %(b)s FROM bm25_docs;

INSERT INTO bm25_terms (term, df, idf)
SELECT term, count(*),
       ln(1 + ((SELECT n_docs FROM bm25_stats) - count(*) + 0.5) / (count(*) + 0.5))
FROM bm25_postings GROUP BY term;

UPDATE bm25_postings po
SET weight = t.idf * po.tf * (s.k1 + 1) / (po.tf + s.k1 * (1 - s.b + s.b * d.len / s.avg_len))
FROM bm25_terms t, bm25_docs d, bm25_stats s
WHERE t.term = po.term AND d.product_id = po.product_id;

VACUUM ANALYZE bm25_postings; ANALYZE bm25_docs; ANALYZE bm25_terms;
"""


def _log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def upsert_products(products: list[dict[str, Any]]) -> None:
    sql = """
        INSERT INTO products (id, name, brand, shelf, categories, labels, allergens, ingredients,
                              quantity, nutrition, nutriscore, nova, image_url, popularity, facets)
        VALUES (%(id)s, %(name)s, %(brand)s, %(shelf)s, %(categories)s, %(labels)s, %(allergens)s,
                %(ingredients)s, %(quantity)s, %(nutrition)s, %(nutriscore)s, %(nova)s,
                %(image_url)s, %(popularity)s, %(facets)s)
        ON CONFLICT (id) DO UPDATE SET
            name = EXCLUDED.name, brand = EXCLUDED.brand, shelf = EXCLUDED.shelf,
            categories = EXCLUDED.categories, labels = EXCLUDED.labels,
            allergens = EXCLUDED.allergens, ingredients = EXCLUDED.ingredients,
            quantity = EXCLUDED.quantity, nutrition = EXCLUDED.nutrition,
            nutriscore = EXCLUDED.nutriscore, nova = EXCLUDED.nova,
            image_url = EXCLUDED.image_url, popularity = EXCLUDED.popularity,
            facets = EXCLUDED.facets, updated_at = now()
    """
    rows = [
        {
            **p,
            "nutrition": Jsonb(p.get("nutrition") or {}),
            "facets": " ".join([*p.get("categories", []), *p.get("labels", [])]),
        }
        for p in products
    ]
    with connection() as conn, conn.transaction(), conn.cursor() as cur:
        cur.executemany(sql, rows)


def rebuild_bm25() -> dict[str, Any]:
    with connection() as conn:
        for statement in BM25_REBUILD_SQL.split(";"):
            if statement.strip():
                conn.execute(statement, {"k1": BM25_K1, "b": BM25_B} if "%(" in statement else None)
        stats = conn.execute("SELECT n_docs, avg_len FROM bm25_stats").fetchone()
        terms = conn.execute("SELECT count(*) AS n FROM bm25_terms").fetchone()
    assert stats is not None and terms is not None
    return {**stats, "terms": terms["n"]}


def _register_model() -> None:
    with connection() as conn:
        conn.execute(
            """
            INSERT INTO embedding_models (model_id, dim, library, query_prefix)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (model_id) DO UPDATE SET library = EXCLUDED.library,
                query_prefix = EXCLUDED.query_prefix
            """,
            (
                embeddings.MODEL_ID,
                embeddings.DIM,
                embeddings.library_version(),
                embeddings.QUERY_INSTRUCTION,
            ),
        )


def _count_embedded() -> None:
    with connection() as conn:
        conn.execute(
            "UPDATE embedding_models SET products_embedded = "
            "(SELECT count(*) FROM product_embeddings WHERE model_id = %s) WHERE model_id = %s",
            (embeddings.MODEL_ID, embeddings.MODEL_ID),
        )


def embed_products(products: list[dict[str, Any]], batch: int = 512) -> int:
    _register_model()
    done = 0
    started = time.monotonic()
    for i in range(0, len(products), batch):
        chunk = products[i : i + batch]
        vectors = list(embeddings.embed_documents(embeddings.product_text(p) for p in chunk))
        with connection() as conn, conn.transaction(), conn.cursor() as cur:
            cur.executemany(
                """
                INSERT INTO product_embeddings (product_id, model_id, embedding)
                VALUES (%s, %s, %s)
                ON CONFLICT (product_id) DO UPDATE SET model_id = EXCLUDED.model_id,
                    embedding = EXCLUDED.embedding
                """,
                [(p["id"], embeddings.MODEL_ID, v) for p, v in zip(chunk, vectors, strict=True)],
            )
        done += len(chunk)
        rate = done / max(time.monotonic() - started, 1e-6)
        _log(f"  embedded {done:,}/{len(products):,} ({rate:.0f}/s)")
    _count_embedded()
    return done


def _text_hash(p: dict[str, Any]) -> int:
    return int.from_bytes(hashlib.sha1(embeddings.product_text(p).encode()).digest()[:8], "big")


def export_embeddings(products: list[dict[str, Any]], path: Path) -> int:
    """Write the stored embeddings of `products` to a compressed .npz (float16).

    Each vector is stored with a hash of the text it was computed from, so a loader can tell
    when product data or product_text() changed and the vector is stale.
    """
    by_id = {p["id"]: p for p in products}
    with connection() as conn:
        rows = conn.execute(
            "SELECT product_id, embedding FROM product_embeddings WHERE model_id = %s "
            "ORDER BY product_id",
            (embeddings.MODEL_ID,),
        ).fetchall()
    rows = [r for r in rows if r["product_id"] in by_id]
    ids = np.array([r["product_id"] for r in rows])
    vectors = np.stack([np.asarray(r["embedding"].to_numpy(), dtype=np.float16) for r in rows])
    hashes = np.array([_text_hash(by_id[i]) for i in ids], dtype=np.uint64)
    np.savez_compressed(
        path, ids=ids, vectors=vectors, text_sha1=hashes, model_id=np.array(embeddings.MODEL_ID)
    )
    return len(rows)


def load_precomputed(products: list[dict[str, Any]], path: Path, batch: int = 2000) -> int:
    """Insert vectors from export_embeddings() for products whose text hasn't changed."""
    data = np.load(path)
    if str(data["model_id"]) != embeddings.MODEL_ID:
        _log(f"  {path.name} is for {data['model_id']}, not {embeddings.MODEL_ID}: ignored")
        return 0
    index = {pid: i for i, pid in enumerate(data["ids"].tolist())}
    hashes, vectors = data["text_sha1"], data["vectors"]
    rows = []
    for p in products:
        i = index.get(p["id"])
        if i is not None and int(hashes[i]) == _text_hash(p):
            rows.append((p["id"], embeddings.MODEL_ID, vectors[i].astype(np.float32)))
    _register_model()
    for start in range(0, len(rows), batch):
        with connection() as conn, conn.transaction(), conn.cursor() as cur:
            cur.executemany(
                """
                INSERT INTO product_embeddings (product_id, model_id, embedding)
                VALUES (%s, %s, %s)
                ON CONFLICT (product_id) DO UPDATE SET model_id = EXCLUDED.model_id,
                    embedding = EXCLUDED.embedding
                """,
                rows[start : start + batch],
            )
    _count_embedded()
    return len(rows)


def load_products(
    products: list[dict[str, Any]], embed: bool = True, precomputed: Path | None = None
) -> None:
    _log(f"Loading {len(products):,} products")
    t = time.monotonic()
    upsert_products(products)
    _log(f"  upserted in {time.monotonic() - t:.1f} s")
    t = time.monotonic()
    stats = rebuild_bm25()
    _log(f"  BM25 index rebuilt in {time.monotonic() - t:.1f} s: {json.dumps(stats, default=str)}")
    if embed and precomputed is not None and precomputed.exists():
        t = time.monotonic()
        n = load_precomputed(products, precomputed)
        _log(
            f"  {n:,} precomputed embeddings loaded from {precomputed.name} in "
            f"{time.monotonic() - t:.1f} s"
        )
    if embed:
        with connection() as conn:
            have = {
                r["product_id"]
                for r in conn.execute(
                    "SELECT product_id FROM product_embeddings WHERE model_id = %s",
                    (embeddings.MODEL_ID,),
                )
            }
        todo = [p for p in products if p["id"] not in have]
        _log(
            f"  {len(have):,} already embedded with {embeddings.MODEL_ID}; embedding {len(todo):,}"
        )
        if todo:
            embed_products(todo)
    _log("Done.")
