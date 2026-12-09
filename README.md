# Shelfwise

**AI product search that is measured, budgeted and safe.** Type what you need in plain words
("sleep supplement without melatonin", "protien powder chocolate") and get ranked snacks,
drinks and supplements, each with a one-line reason it matches.

Under the hood: BM25 and vector search over 22,812 Open Food Facts products, merged with
Reciprocal Rank Fusion, then reordered by a small LLM that may only *rerank*, never invent.
Every change is scored against a labelled eval set in CI. Every search records its cost,
latency and which path served it. A hard daily budget and a 4-second timeout fall back to
the non-AI ranking, so search never breaks.

| | nDCG@10 | MRR | Recall@20 | p95 latency | $ / 1k searches |
|---|---|---|---|---|---|
| Keyword (BM25) | 0.620 | 0.746 | 0.527 | 28 ms | $0 |
| Meaning (vectors) | 0.661 | 0.818 | 0.600 | 42 ms | $0 |
| **Hybrid (RRF)** | **0.689** | **0.839** | **0.624** | 60 ms | $0 |
| Hybrid + LLM rerank | *not measured yet*¹ | | | 2.0–2.7 s (4 calls)² | ≈ $0.85 (estimate)² |

60 queries, 2,245 graded judgements, from `evals/run.py`. ¹ The rerank eval needs an
OpenRouter API key and hasn't been run yet; see [Run the rerank eval](#run-the-rerank-eval).
The table will be updated from `evals/results/` when it has. ² Spot measurements of `rerank.v3`
through OpenRouter from the deployed API, not the eval set (ADR-009).

## Quick start

You need Docker. An API key is optional.

```bash
git clone https://github.com/amirsaeed671/Shelfwise.git
```

```bash
cd Shelfwise
```

```bash
cp .env.example .env
```

```bash
docker compose up --build
```

Open <http://localhost:3000>. The first start builds the images and loads the snapshot,
precomputed embeddings included (about a minute once the images are built). Later starts skip
the load.

- **Without a key** every search works. "AI rerank" results are served in hybrid order with
  a *Basic ranking* badge explaining why.
- **With a key** put `OPENROUTER_API_KEY=...` in `.env` and restart the `api` service. The
  rerank goes through [OpenRouter](https://openrouter.ai) to `anthropic/claude-haiku-5.5`
  (ADR-008). To call Anthropic directly instead, set `SHELFWISE_RERANK_PROVIDER=anthropic`,
  `SHELFWISE_PROMPT_VERSION=rerank.v1` and `ANTHROPIC_API_KEY`.
- **To see the AI path without a key**, set `SHELFWISE_RERANK_PROVIDER=fake`: a free,
  deterministic stand-in that ranks by name overlap and writes placeholder reasons.
- Port 5432 already taken? Set `SHELFWISE_DB_PORT=55432`.

Services: web on :3000, API on :8000 (`/docs` for OpenAPI, `/health`, `/metrics`),
Postgres on :5432. Everything binds to 127.0.0.1.

### Without Docker

```bash
cd apps/api && uv sync && uv run alembic upgrade head && uv run python ../../data/ingest.py load
```

```bash
cd apps/api && uv run uvicorn shelfwise.main:app --reload --no-access-log
```

```bash
cd apps/web && npm install && npm run dev
```

The API reads `SHELFWISE_DATABASE_URL` (default
`postgresql://shelfwise:shelfwise@localhost:5432/shelfwise`); the database needs the `vector`
extension available.

## How it works

```
 query ─▶ validate + rate limit
       ─▶ BM25 top 50 ┐
          vector top 50┘─▶ RRF top 20
       ─▶ budget/price check ──(no)──────────────┐
       ─▶ LLM rerank (4 s) ──(timeout/error)─────┤
       ─▶ validate IDs + reasons                 ▼
       ─▶ results (path = rerank)       hybrid order (path = fallback-*)
       ─▶ query_log row: tokens, $, latency, prompt version, path
```

Details, diagrams and the data model are in [docs/architecture.md](docs/architecture.md).
Decisions are recorded as ADRs:

1. [Postgres + pgvector, not a separate vector database](docs/adr/001-postgres-pgvector.md)
2. [A local open embedding model, not a hosted API](docs/adr/002-local-embeddings.md)
3. [Hybrid BM25 + vectors with RRF, not vectors alone](docs/adr/003-hybrid-rrf.md)
4. [How the eval set was built, and its biases](docs/adr/004-eval-set.md)
5. [Rerank the top 20 rather than generate answers](docs/adr/005-rerank-not-generate.md)
6. [Model choice, pinned version, cost/quality tradeoff](docs/adr/006-model-choice.md)
7. [Hosting for web, API and database](docs/adr/007-hosting.md)
8. [Route the rerank through OpenRouter](docs/adr/008-openrouter.md)
9. [Turn reasoning off and shorten the rerank output](docs/adr/009-rerank-latency.md)

## Evals

```bash
cd apps/api && uv run python ../../evals/run.py --mode ci --check
```

- `evals/queries.jsonl`: 60 queries (plain, constraint, intent, misspelled), graded 0–3.
- `evals/run.py`: nDCG@10, MRR, recall@20, unjudged@10, p50/p95 latency and cost per
  1,000, overall and by query type. `--save` writes `evals/results/<timestamp>-<mode>.json`
  with the git SHA, prompt version, model ID and embedding model.
- **CI gate:** on every push and pull request, CI loads the snapshot into a fresh pgvector
  database and fails if any mode's nDCG@10 is more than 0.02 below `evals/baseline.json`.
- `evals/injection.py`: 12 planted-instruction attacks, each compared against a control run.

### Run the rerank eval

About 60 model calls, roughly $0.04 on `anthropic/claude-haiku-5.5` through OpenRouter:

```bash
cd apps/api && OPENROUTER_API_KEY=... uv run python ../../evals/run.py --mode rerank --save --update-baseline
```

```bash
cd apps/api && OPENROUTER_API_KEY=... uv run python ../../evals/injection.py --save
```

Commit the new `evals/results/*.json` and `evals/baseline.json`. In CI, add the key as the
`OPENROUTER_API_KEY` repository secret and the rerank gate and injection checks switch on
(never on forks).

## Cost and safety controls

- **Pinned model.** `prompts/rerank.v1.yaml` names an exact model ID. Changing the model or
  prompt means a new version file and a new eval run.
- **Price table.** `apps/api/shelfwise/costs.py`, keyed by model ID with the date checked.
  An unpriced model is never called.
- **Daily cap.** `SHELFWISE_DAILY_BUDGET_USD` (default $1.00, UTC day). Each call reserves
  its worst-case cost first, so concurrent requests can't overshoot. Over the cap, search
  falls back to hybrid and says so.
- **Timeout.** 4 s, no retries; the fallback is the retry. Reasoning is switched off per
  request, because OpenRouter turns it on by default for this model (ADR-009).
- **Rerank, don't generate.** The model can only reorder 20 retrieved products. Unknown IDs
  are dropped and counted; reasons are stripped of links and markup and capped at 140
  characters.
- **Untrusted product text.** Delimited, JSON-encoded and length-capped in the user turn,
  never in the system prompt.
- **Input validation and rate limiting** on `/search`: 2–200 characters, a safe character
  set, 30 searches a minute per IP.
- **Observability.** `/metrics` (and the web page of the same name): searches per day,
  fallback rate, p50/p95 with and without rerank, cost per 1,000, budget left, latest evals.

## Data handling

- **What goes to the model:** the shopper's query and public product data (names, brands,
  categories, labels, allergens, nutrition, ingredients). Nothing else. No account, cookie
  or personal data is collected.
- **What is logged:** each search's text, the path that served it, tokens, cost and latency,
  in `query_log`. **No IP address or user identifier is stored.** IPs are used only as
  in-memory rate-limit keys.
- **Retention:** rows older than 30 days (`SHELFWISE_LOG_RETENTION_DAYS`) are deleted when
  the API starts. On a long-running deployment, also run `querylog.purge_old()` daily.
- **Secrets:** API keys live in environment variables only, never in the repository.
  `.env` is git-ignored and CI runs gitleaks on every push.
- **Model provider:** queries and product data sent for reranking pass through OpenRouter
  and are processed by Anthropic, under each one's API terms (ADR-008).

## Known limits

- **The rerank's quality gain is not measured yet** (it needs a key). The labels were drafted
  by an AI model, so a measured gain will be an upper bound until people re-label a sample
  (ADR-004).
- **60 queries, not 150.** That's enough to catch regressions of about 0.02 nDCG@10, not to
  rank close alternatives. Per-type numbers rest on 15 queries each.
- **Retrieval doesn't understand negation or numbers.** "Without melatonin" and "under 200
  kcal" are only handled if the rerank runs. The fallback can show products the shopper
  excluded.
- **Recall is capped at the hybrid top 20.** If the right product isn't there, the rerank
  can't find it (hybrid recall@20 is 0.62).
- **Reasons are generated, not verified.** They come from fields the model was shown, but a
  reason can overstate a fact. Don't treat them as nutrition or allergy advice.
- **Open Food Facts data is crowd-sourced.** Nutrition and allergen fields can be missing or
  wrong. Products are English-market only, in three shelves, a 22,812-item sample.
- **Rate limiting and budget reservations are per process.** Scaling the API out needs a
  shared store (spend itself is shared through Postgres).
- **Exact vector search doesn't scale forever.** Vectors are scanned exactly (about 20 ms
  at 23k products) so results are identical on every database. Past a few hundred thousand
  products, switch to the HNSW index (`SHELFWISE_VECTOR_EXACT=false`), which is approximate
  and depends on insert order.
- **The demo API sleeps when idle.** It runs on one Fly Sprite with its database (ADR-007).
  The first search after a quiet spell waits a few seconds for the wake-up and model load,
  and there is no failover.
- **English only.** Queries in other languages are accepted but retrieval is tuned for
  English.

## Deploy

**Live:** web at <https://shelfwise-ruby.vercel.app>, API at
<https://shelfwise-api-b7gyi.sprites.app> (`/health`, `/metrics`). Why this layout: ADR-007.

- **Web on Vercel.** Project root `apps/web`, linked to this repository: pushes to `main`
  deploy production, pull requests get previews. `NEXT_PUBLIC_API_URL` is set to the API URL
  (it is baked in at build time, so changing it needs a redeploy).
- **API + Postgres on one Fly Sprite.** Two Sprite services from `deploy/sprite/`:
  `postgres` (Postgres 18 + pgvector) and `api` (uvicorn on :8000, which the Sprite URL
  routes to). Settings are in `~/config/api.env`; see `deploy/sprite/api.env.example`.

To rebuild the Sprite from scratch:

1. Install `postgresql-18` and `postgresql-18-pgvector`; create the `shelfwise` role and
   database and `CREATE EXTENSION vector`.
2. `git clone` this repository to `~/app`, then in `~/app/apps/api`: `uv sync --frozen
   --no-dev`, `alembic upgrade head`, `python ../../data/ingest.py load` (about a minute; it
   uses the committed vectors).
3. Register the services: `sprite-env services create postgres --cmd
   ~/app/deploy/sprite/run-postgres.sh`, then `sprite-env services create api --cmd
   ~/app/deploy/sprite/run-api.sh --needs postgres --http-port 8000`.
4. Make the URL public: `sprite url update --auth public` (from the `sprite` CLI).
5. Add the web domain to `SHELFWISE_CORS_ORIGINS` and restart `api`.

**Updating the API:** `git pull` in `~/app` on the Sprite, `uv sync --frozen --no-dev`,
`alembic upgrade head` if migrations changed, then `sprite-env services restart api`.
Prompt or model changes ship only with a committed eval result.

**Rerank in production** needs `OPENROUTER_API_KEY` in `~/config/api.env`. Without it every
rerank request is served by the hybrid ranking and labelled `fallback-disabled`.

`docker compose up` remains the reference setup, and the proposed Fly app + managed
Postgres layout still works from `apps/api/Dockerfile` (ADR-007).

## Repository layout

```
apps/api/        FastAPI service (retrieve, rerank, budget, costs, guard) + pytest
apps/web/        Next.js app + Vitest + Playwright
prompts/         versioned rerank prompts, model pinned
evals/           queries, grades, pools, runner, injection cases, baseline, results
data/            Open Food Facts ingest and the committed snapshot
docs/            architecture and ADRs
```

## Development

```bash
cd apps/api && uv run ruff check . ../../evals ../../data && uv run mypy shelfwise tests && uv run pytest
```

```bash
cd apps/web && npm run lint && npm run typecheck && npm test && npx playwright test
```

Database-backed tests in `apps/api/tests/test_db.py` skip themselves when Postgres isn't
reachable. Playwright mocks the API, so E2E needs no database or key.

## AI collaboration

This project was built with **Claude Code** (Anthropic) working in a cloud session from a
written project plan.

- **What the AI did:** most of the implementation. That covers the ingest filters, the
  schema, BM25 in SQL, retrieval and RRF, the rerank pipeline and fallbacks, the cost and
  budget logic, the eval runner, the tests, the web app, CI, Docker and these docs. It also
  **drafted the 2,245 relevance grades** (see the bias note in ADR-004).
- **What the owner did:** set the goals, success criteria, stack and milestones; chose the
  grading rubric and what counts as a regression; reviews the decisions recorded in the ADRs;
  and owns the remaining human steps (the human re-labelling sample, the keyed rerank eval,
  deployment).
- **Where the AI got it wrong (and how it was caught):**
  - Its first BM25 query computed scores at query time and took about 480 ms. Profiling led to
    precomputed per-term weights (1–65 ms, identical rankings).
  - Its first eval pools left 110 of the hybrid's top-20 products unjudged, because they came
    from depth 50, not 20. The `unjudged@10` metric exposed it; the pools were extended and
    graded.
  - Text hashes for precomputed embeddings were stored as NumPy `S8` bytes, which silently
    drop trailing zero bytes. About 1 in 256 vectors failed to match and were re-embedded. A
    count in the load log gave it away; the hashes are now `uint64`.
  - The budget tests passed a $0 "fake" model, so the budget never applied. The tests failed
    and now use a reranker priced like the real one.
  - The web home page called a client-only helper from a server component. The Playwright run
    caught it before any user would have.
  - The labels themselves are model judgements: the biggest open risk, not yet checked by
    people.

## Credits and licence

Product data © [Open Food Facts](https://world.openfoodfacts.org) contributors, available
under the [Open Database License (ODbL) 1.0](https://opendatacommons.org/licenses/odbl/1-0/);
individual contents under the Database Contents License, images under CC BY-SA. The
snapshot in `data/snapshot/` is a filtered derivative database and is shared under the ODbL.

Embeddings: [BAAI/bge-small-en-v1.5](https://huggingface.co/BAAI/bge-small-en-v1.5) (MIT).

Code: MIT, see [LICENSE](LICENSE).
