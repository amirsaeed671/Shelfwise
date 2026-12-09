# ADR-006: Rerank model, pinned version, and the cost/quality tradeoff

**Status:** Accepted · 2026-12-04 · rerank quality numbers pending a keyed eval run · the same model is now reached through OpenRouter by default (ADR-008); timeout, output length and measured cost updated in ADR-009

## Context

The rerank runs on every search, inside a 2-second budget, on about 3,500 input tokens
(the system prompt plus 20 candidates: 12,700 characters on average over the eval queries) and up to about 600 output tokens (10 reasons plus 20 IDs). It needs reliable
structured output, sound judgement on constraints ("no melatonin", "under 5 g carbs"), and a
price that keeps a public demo under a daily cap.

## Decision

- **Model:** `claude-haiku-5-5`, Anthropic's small, fast tier, pinned by exact ID in
  `prompts/rerank.v1.yaml`. The application never asks for "latest": a model change is a new
  prompt version (`rerank.v2.*`) with its own eval run.
- **Settings:** structured outputs (`messages.parse` against a Pydantic schema), thinking
  disabled, `effort: low`, `max_tokens: 1200`, a 2.0 s client timeout and no SDK retries (a
  retry can't fit in the budget; the hybrid fallback is the retry). The model rejects
  non-default sampling parameters, so no temperature is set; consistency comes from the
  schema and a narrow task.
- **Prices** live in `apps/api/shelfwise/costs.py`, keyed by exact model ID with the date
  they were checked (2026-12-04): $0.10 per million input tokens, $0.50 per million output.
  A model with no price entry is never called: the search falls back and logs why.
- **Budget:** `SHELFWISE_DAILY_BUDGET_USD` (default $1.00) is a hard cap per UTC day. Before
  each call the API reserves the call's *worst-case* cost (input characters ÷ 3 as tokens,
  plus `max_tokens` of output), so concurrent requests can't overshoot. Spend is read from
  `query_log`, so it survives restarts and is shared across processes.

## Expected cost

At about 3,500 input and 600 output tokens: 3,500 × $0.10/M + 600 × $0.50/M ≈ **$0.00065
per search, or about $0.65 per 1,000 searches**. Output is nearly half the bill, which is why
only the top 10 get reasons. The $1.00 default cap allows roughly 1,500 reranked searches a
day before every search falls back to hybrid. The worst-case reservation per call is about
$0.001 (input at 3 characters per token, full `max_tokens` of output), released as soon as
the call ends. Retrieval and embeddings cost nothing per query (ADR-002).

## Consequences

- **The quality claim is not measured yet.** Running `evals/run.py --mode rerank --save`
  needs an `ANTHROPIC_API_KEY`; the result file will record nDCG@10, cost per 1,000 and p95
  next to the hybrid baseline (0.689 nDCG@10, p95 60 ms). If the rerank does not beat
  the hybrid by more than the 0.02 noise band, that is the result, and the default mode
  should become `hybrid`. See ADR-004 for why any measured gain is an upper bound.
- A larger model (`claude-sonnet-5-5`, about 20× the price) is the obvious comparison and is
  already priced in `costs.py`: one `rerank.v2` file and one eval run.
- p95 under 2.5 s depends on provider latency, which we don't control. Timeouts are served by
  the fallback, counted on `/metrics`, and cost only the input tokens the provider may bill.
