# ADR-008: Route the rerank through OpenRouter

**Status:** Accepted · 2026-12-09 · amends ADR-006 (same model, different route)

## Context

The rerank was written against the Anthropic API directly (ADR-006). The owner's model
account is on OpenRouter, which serves the same model, `claude-haiku-5.5`, through an
OpenAI-compatible chat completions API at the same per-token price.

## Decision

- Add an `openrouter` provider (`OpenRouterReranker`) and make it the default.
  `SHELFWISE_RERANK_PROVIDER=anthropic` still calls Anthropic directly.
- A route change is a model change: the new prompt version `rerank.v2` pins
  `anthropic/claude-haiku-5.5` and reuses `rerank.v1.md` unchanged. `rerank.v1` stays pinned to
  `claude-haiku-5-5` for the direct route. Each reranker refuses a prompt for another model.
- Output uses OpenRouter's strict JSON schema (`response_format: json_schema`) with
  `provider.require_parameters`, so requests only go to hosts that enforce the schema.
  The schema is written out by hand (strict mode wants no `$ref`s and
  `additionalProperties: false`); a test keeps it in step with `RerankOutput`.
- Same safety contract as before: 2 s timeout, no retries, product text only in the user
  turn, IDs validated in code, and every failure (HTTP error, out of credits, refusal,
  truncation, bad JSON) raises, so search falls back to hybrid and logs why.
- Prices for the OpenRouter IDs are in `costs.py`, from OpenRouter's models API.
- Key: `OPENROUTER_API_KEY`, environment only, as before.

## Consequences

- One more company sees each rerank request: OpenRouter forwards the query and product data
  to Anthropic. No personal data is sent (see the README's data handling section).
- Anthropic's `effort` setting isn't sent on this route. **Correction (ADR-009):** this ADR
  assumed Claude wouldn't reason unless asked. Through OpenRouter it does by default, which
  made every `rerank.v2` call time out; reasoning is now switched off explicitly.
- OpenRouter charges a fee when credits are bought, not per call, so the logged per-search
  cost excludes it.
- If OpenRouter is down or out of credits, every search serves the hybrid ranking, labelled.
