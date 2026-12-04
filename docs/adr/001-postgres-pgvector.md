# ADR-001: Postgres + pgvector instead of a separate vector database

**Status:** Accepted · 2026-12-04

## Context

Shelfwise needs three kinds of storage: product records, a keyword index and a vector index,
plus a log of every search for cost and latency. The catalogue is small (22,812 products,
345 MB on disk with every index). A dedicated vector database (Pinecone, Qdrant, Weaviate)
would mean a second system to run, a second copy of the data to keep in sync, and a network
hop between the keyword and vector halves of every search.

## Decision

Use one Postgres 16 database with the pgvector extension:

- `products` holds the catalogue and a generated, field-weighted `tsvector`.
- `bm25_*` tables hold a precomputed BM25 index (see ADR-003).
- `product_embeddings` holds 384-dimension vectors, searched by cosine distance, with an
  HNSW index ready for when the catalogue outgrows an exact scan.
- `query_log` holds one row per search: path, tokens, cost, latency, prompt version.

Schema changes go through Alembic migrations.

## Consequences

- One service in `docker compose`, one backup, one connection pool. Keyword and vector
  retrieval read the same snapshot, so they can never disagree about which products exist.
- The budget check is a `SUM` over `query_log`, so the spend cap is shared by every API
  process for free.
- HNSW in pgvector is approximate and its graph depends on insert order: CI's fresh database
  scored vector search 0.007 nDCG@10 higher than the development database, from the same
  snapshot. That eats a third of the 0.02 regression budget, so vector search is an exact
  scan by default (about 20 ms at this size) and every database returns the same results.
  HNSW is one setting away (`SHELFWISE_VECTOR_EXACT=false`) for a larger catalogue.
- Past a few million products, or with heavy filtered vector search, a dedicated engine
  could be faster. At this size p95 retrieval is about 60 ms, so that is a later problem.
