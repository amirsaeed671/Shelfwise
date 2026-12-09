# Architecture

Shelfwise is three services: a Next.js web app, a FastAPI search API and one Postgres
database with pgvector. The only paid call is the rerank; everything else runs locally.

```mermaid
flowchart TB
  user([Shopper]) -->|query| web["Next.js web<br/>search · reasons · /metrics · /about-the-evals"]
  web -->|POST /search| guard

  subgraph api [FastAPI API]
    guard["Validate + rate limit<br/>(2–200 chars, allowed charset, 30/min per IP, IP never stored)"]
    guard --> retrieve
    subgraph retrieve [1 · Retrieve]
      bm25["BM25 in Postgres<br/>top 50"]
      vec["pgvector exact cosine<br/>top 50"]
      rrf["Reciprocal Rank Fusion<br/>top 20"]
      bm25 --> rrf
      vec --> rrf
    end
    rrf --> budget{"2 · Budget + price check<br/>reserve worst-case cost"}
    budget -->|allowed| rerank["3 · Rerank (claude-haiku-5.5)<br/>structured output, 4 s timeout"]
    budget -->|over cap / unpriced / no key| fallback
    rerank -->|ok| validate["Validate: known IDs only,<br/>no duplicates, clean reasons"]
    rerank -->|timeout / error / refusal| fallback["Fallback: hybrid order,<br/>no reasons, path labelled"]
    validate --> log
    fallback --> log["4 · Log to query_log<br/>path, tokens, $, latency, prompt version"]
  end

  log -->|results + path| web
  retrieve <--> db[("Postgres 16 + pgvector<br/>products · bm25_* · product_embeddings · query_log")]
  log --> db
  rerank <-->|HTTPS| openrouter[[OpenRouter → Anthropic]]
```

The same pipeline in text, for places that don't render Mermaid:

```
 query ─▶ validate + rate limit
       ─▶ BM25 top 50 ┐
          vector top 50┘─▶ RRF top 20
       ─▶ budget/price check ──(no)──────────────┐
       ─▶ rerank (4 s) ──(timeout/error/refusal)─┤
       ─▶ validate IDs + reasons                 ▼
       ─▶ results (path = rerank)       results in hybrid order (path = fallback-*)
       ─▶ query_log row (tokens, $, latency, prompt version, path)
```

## Request lifecycle

1. **Validate.** The query is NFKC-normalised, trimmed, 2–200 characters, letters, digits and
   common punctuation only. A per-IP sliding window allows 30 searches a minute; the IP is
   an in-memory key and is never written anywhere.
2. **Retrieve.** BM25 and vector search each return 50 candidates. RRF (k = 60) merges them
   and keeps 20. Typical time: 20–60 ms (eval p95: 60 ms).
3. **Budget.** The API prices the call before making it: the worst case is the input
   characters ÷ 3 as tokens plus `max_tokens` of output. It reserves that amount against
   today's spend (`SUM(query_log.cost_usd)` since 00:00 UTC, plus in-flight reservations).
   If it doesn't fit under `SHELFWISE_DAILY_BUDGET_USD`, the model is not called.
4. **Rerank.** One structured-output call with the query and 20 candidates. Candidate text
   is untrusted: JSON-encoded, length-capped, with angle brackets stripped, inside
   `<candidates>` in the user turn. The output is validated again in code: unknown IDs are
   dropped and counted, missing candidates are appended in hybrid order, reasons are cleaned.
5. **Fallback.** Any failure (timeout, error, refusal, truncated output, unpriced model,
   budget, no key) serves step 2's order with no reasons. `path` says which:
   `fallback-timeout`, `fallback-error`, `fallback-budget` or `fallback-disabled`.
6. **Log.** One `query_log` row per search. A logging failure never fails a search.

## Data model

```mermaid
erDiagram
  products ||--o{ bm25_postings : "indexed as"
  products ||--|| bm25_docs : "has length"
  bm25_terms ||--o{ bm25_postings : "idf for"
  products ||--o| product_embeddings : "embedded as"
  embedding_models ||--o{ product_embeddings : "produced"

  products {
    text id PK "OFF barcode"
    text name
    text brand
    text shelf "supplements | snacks | drinks"
    text_array categories
    text_array labels
    text_array allergens
    text ingredients
    jsonb nutrition "per 100 g"
    text nutriscore
    tsvector search_tsv "generated, weighted A/B/C"
  }
  bm25_postings {
    text term PK
    text product_id PK
    real tf "field-weighted"
    real weight "precomputed BM25 score"
  }
  bm25_docs {
    text product_id PK
    real len
  }
  bm25_terms {
    text term PK
    int df
    real idf
  }
  bm25_stats {
    int n_docs
    real avg_len
    real k1
    real b
  }
  embedding_models {
    text model_id PK
    int dim
    text library
    text query_prefix
  }
  product_embeddings {
    text product_id PK
    text model_id FK
    vector embedding "384-d, cosine (HNSW index available)"
  }
  query_log {
    bigint id PK
    timestamptz created_at
    text query
    text mode "requested"
    text path "served"
    text prompt_version
    text model_id
    int input_tokens
    int output_tokens
    numeric cost_usd
    int latency_ms
    int rerank_ms
    int dropped_ids
    text source "web | eval | test"
  }
```

`query_log` has no IP address or user identifier; rows older than
`SHELFWISE_LOG_RETENTION_DAYS` (30) are deleted at API start-up.

## Where things live

| Concern | Code |
|---|---|
| Retrieval (BM25, vectors, RRF) | `apps/api/shelfwise/retrieve.py` |
| Rerank prompt input, output validation, fake reranker | `apps/api/shelfwise/rerank.py` |
| Pipeline, fallbacks, budget reservations | `apps/api/shelfwise/search.py` |
| Prices per model ID | `apps/api/shelfwise/costs.py` |
| Daily cap | `apps/api/shelfwise/budget.py` |
| Query validation, rate limit | `apps/api/shelfwise/guard.py` |
| Versioned prompts (model pinned) | `prompts/rerank.v3.yaml` + `.md` (OpenRouter, default), `prompts/rerank.v1.yaml` + `.md` (Anthropic direct); `rerank.v2` kept for history |
| Snapshot build and load | `data/ingest.py`, `apps/api/shelfwise/loader.py` |
| Evals | `evals/` (`run.py`, `injection.py`, `queries.jsonl`, `baseline.json`) |
| Decisions | `docs/adr/` |
