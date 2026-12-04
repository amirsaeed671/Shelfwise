# ADR-007: Hosting for the web app, API and database

**Status:** Proposed · 2026-12-04 · not deployed yet

## Context

Three parts with different needs:

- **Web:** a Next.js app with one dynamic route. It should get preview URLs per pull request.
- **API:** a Python container that holds the ONNX embedding model in memory (about 280 MB
  resident, measured) and makes one outbound model call per search. It needs a persistent process; a
  cold start reloads the model (2–3 s).
- **Database:** Postgres 16 with pgvector, about 350 MB with all indexes.

The budget is free or near-free tiers, guarded by the daily model-spend cap.

## Decision

- **Web on Vercel.** Native Next.js hosting, a preview deployment per pull request, and
  `NEXT_PUBLIC_API_URL` set per environment.
- **API on Fly.io**, from `apps/api/Dockerfile` (model baked in), one 1 GB machine in one
  region, with `min_machines_running = 1` so searches never pay the model-load cold start.
  `SHELFWISE_TRUST_PROXY_HEADERS=true` there, because Fly's proxy sets `X-Forwarded-For`.
- **Database on a managed Postgres with pgvector** (Supabase or Neon free tier; both support
  pgvector and fit 350 MB). The seed job (`alembic upgrade head` then `ingest.py load`) runs
  once from a laptop or a one-off Fly machine.
- **Promotion:** pull request → Vercel preview against a staging API and DB → merge to
  `main` → production web deploy; API deploys run from `main` with `fly deploy` after CI
  (including the eval gate) passes.

## Consequences

- Three providers, each on the platform it is best at. The cost of that is three dashboards
  and an API URL to keep in sync.
- The API's single machine is a single point of failure for the demo. The web app shows a
  clear error state, and nothing is lost: the database is managed.
- The in-memory rate limiter is per machine. If the API scales out, it needs a shared store
  (Postgres or Redis). That is noted in the README's known limits.
- Alternatives considered: Render and Railway (similar, simpler single dashboard, but cold
  starts on the free tier unload the model); a single VM with `docker compose` (cheapest,
  but no preview environments and we run the database ourselves).
