# ADR-007: Hosting for the web app, API and database

**Status:** Accepted · 2026-12-04 · deployed (supersedes the Proposed version of the same date)

## Context

Three parts with different needs:

- **Web:** a Next.js app with one dynamic route. It should get preview URLs per pull request.
- **API:** a Python process that holds the ONNX embedding model in memory (about 280 MB
  resident, measured) and makes one outbound model call per search. It needs a persistent
  process; a cold start reloads the model (2–3 s).
- **Database:** Postgres with pgvector, about 350 MB with all indexes.

The budget is free or near-free tiers, guarded by the daily model-spend cap.

The proposed plan was Vercel + a Fly.io app (from `apps/api/Dockerfile`) + Supabase or Neon.
Two facts changed it at deploy time:

- The Supabase organization was at its free-tier limit of active projects, and pausing an
  unrelated project to make room was not ours to decide.
- The tooling available for the deploy could create and run **Fly Sprites** (persistent
  Firecracker VMs with a public URL) but not create classic Fly apps.

## Decision

- **Web on Vercel** (project `shelfwise`, root `apps/web`, linked to the GitHub repository).
  Pushes to `main` deploy production; pull requests get preview URLs.
  `NEXT_PUBLIC_API_URL` points at the API's Sprite URL.
- **API and database together on one Fly Sprite** (`shelfwise-api`). Postgres 18 +
  pgvector and the API run as two Sprite services (`postgres`, then `api`, which `needs`
  it), from `deploy/sprite/run-postgres.sh` and `deploy/sprite/run-api.sh`. The Sprite URL
  routes to port 8000. Settings live in `~/config/api.env` (mode 600) on the Sprite.
- The database is seeded with the same commands as everywhere else: `alembic upgrade head`,
  then `data/ingest.py load` from the committed snapshot and precomputed vectors.
- **Promotion:** pull request → Vercel preview (against the production API; there is no
  staging API) → merge to `main` once CI, including the eval gate, is green → Vercel deploys
  the web app; the API is updated with `git pull` on the Sprite and a service restart.

## Consequences

- One machine holds the API and its data. The demo has a single point of failure and no
  managed backups; Sprite checkpoints are the backup mechanism. The data is reproducible from
  the repository, and `query_log` is the only state that would be lost.
- Sprites sleep when idle. The first search after a sleep pays the wake-up and the model load
  (a few seconds); the web app's loading state covers it. This breaks the "no cold start"
  intent of the proposal and is listed in the README's known limits.
- The Sprite URL must be set to public (`sprite url update --auth public`), otherwise the
  browser is redirected to a login page.
- The in-memory rate limiter is per process; it is fine for one Sprite. Whether to trust
  `X-Forwarded-For` depends on the Sprite proxy setting it; until checked,
  `SHELFWISE_TRUST_PROXY_HEADERS` stays `false`, which makes the per-IP limit effectively a
  global one.
- Moving to the proposed layout later is cheap: `apps/api/Dockerfile` and the managed-Postgres
  seed steps are unchanged, and only `NEXT_PUBLIC_API_URL` and CORS need to follow.
- Alternatives considered: Render and Railway (simpler, but free-tier cold starts unload the
  model); a single VM with `docker compose` (closest to what we run, but no preview
  environments for the web app).
