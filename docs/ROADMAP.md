# Roadmap

Status against the project plan's milestones. Unchecked items are the open issues; each can
become a GitHub issue with the label shown.

## M1: Baseline search ✅

- [x] `setup` Monorepo, `docker compose` with Postgres + pgvector, README quick start
- [x] `data` Ingest: filter Open Food Facts to 22,812 English-market products, report drops
- [x] `data` Local embeddings, model recorded in `embedding_models`, vectors shipped in the snapshot
- [x] `api` BM25 in Postgres (real Okapi BM25, field-weighted, precomputed)
- [x] `api` Vector retrieval with pgvector (HNSW)
- [x] `api` RRF merge; `POST /search` returns the top 20
- [x] `web` Search page, empty and error states, mobile layout
- [x] `ci` Lint, typecheck, pytest, Vitest on every push and pull request
- [x] `docs` ADR-001 to ADR-003

## M2: Evals ✅ (with 60 queries, not 150)

- [x] `evals` 60 queries across plain, constraint, intent and misspelled
- [x] `evals` Pooled labels 0–3 (2,245 judgements)
- [x] `evals` `run.py`: nDCG@10, MRR, recall@20, unjudged@10, latency, cost
- [x] `evals` BM25, vector and hybrid scored; `baseline.json` committed
- [x] `ci` Eval gate: fail on a drop of more than 0.02 nDCG@10
- [x] `docs` ADR-004
- [ ] `evals` Grow to about 150 queries (pool with `evals/pool.py`, grade in `grades.txt`)
- [ ] `evals` Human labels: 2–3 people label the same 30 queries; report agreement and the
      rerank gain on human labels only

## M3: LLM rerank, cost and fallback (built; measurement pending)

- [x] `prompts` `rerank.v1`, model pinned by ID
- [x] `api` Structured-output rerank, unknown IDs dropped and counted
- [x] `api` Timeout (2 s, now 4 s: ADR-009) and fallback; response and log say which path served it
- [x] `api` Price table per model ID; tokens, cost, latency, prompt version, path in `query_log`
- [x] `api` Daily budget cap with worst-case reservations
- [x] `web` "Why it matches" reasons
- [x] `docs` ADR-005, ADR-006
- [ ] `evals` **Run the rerank eval with a key** and commit the result + baseline
      (`evals/run.py --mode rerank --save --update-baseline`)
- [ ] `ci` Add the `OPENROUTER_API_KEY` repository secret so the rerank gate runs on `main`

## M4: Safety, metrics, ship

- [x] `security` `injection.jsonl` (12 cases) and a control-vs-attack runner
- [x] `security` Product text delimited, JSON-encoded, capped; never in the system prompt
- [x] `security` Query validation; per-IP rate limit; no IPs in logs
- [x] `web` `/metrics`: searches/day, fallback rate, p50/p95, cost per 1k, budget, latest evals
- [x] `web` Playwright E2E with a mocked API, including the fallback state
- [x] `docs` Architecture diagram and data model; ADR-007
- [x] `docs` Known limits, AI collaboration note, data handling statement
- [ ] `security` **Run the injection eval against the real model** and publish the result
- [x] `deploy` Web on Vercel; API + Postgres/pgvector on a Fly Sprite (ADR-007)
- [ ] `deploy` Set `OPENROUTER_API_KEY` on the deployed API so rerank serves live traffic
- [ ] `deploy` Check the Sprite proxy sets `X-Forwarded-For`, then enable `SHELFWISE_TRUST_PROXY_HEADERS`
- [ ] `ops` Daily `query_log` purge job on the deployed API (start-up purge exists)

## v2 ideas

- Typo-tolerant lexical layer (pg_trgm) so misspelled queries don't rely on vectors alone
- Structured filters parsed from the query ("under 200 kcal", "no nuts") applied before rerank
- Cache rerank results for repeated queries (same query + same candidates + same prompt)
- Compare `claude-sonnet-5.5` as `rerank.v4` on quality per dollar
- Shared rate-limit store so the API can scale out
