# ADR-009: Turn reasoning off and shorten the rerank output

**Status:** Accepted · 2026-12-09 · amends ADR-006 and ADR-008

## Context

After the switch to OpenRouter (ADR-008), every rerank in the first keyed eval run timed out
at 2 s, and the deployed API showed the same. Timing single calls from the deployed API with
a 30 s limit:

| `rerank.v2` (all 20 IDs, 10 reasons) | time | output tokens |
|---|---|---|
| protein bar | 3.3 s | 518 |
| sleep supplement without melatonin | 5.5 s | hit `max_tokens` (1,200) |
| protien powder chocolate | 5.5 s | 901 |

The visible answer was only about 700 characters. OpenRouter's usage showed why: **730–980
of the output tokens were hidden reasoning**. OpenRouter enables reasoning by default for this
model, and ADR-008 wrongly assumed it would stay off unless asked. Input was also larger than
ADR-006 estimated: about 6,100–6,400 tokens, not 3,500.

Same two queries, reasoning set explicitly (`rerank.v3` prompt, 30 s limit):

| request | time | output tokens | reasoning tokens |
|---|---|---|---|
| nothing sent | 5.1–5.4 s | 1,038–1,299 | 730–980 |
| `reasoning: {enabled: false}` | 2.0–2.7 s | 397–454 | 0 |
| `reasoning: {effort: "none"}` | 2.1–2.4 s | 362–460 | 0 |

## Decision

- The OpenRouter request sends `reasoning: {enabled: false}` whenever the prompt says
  `thinking: disabled`, as the direct Anthropic route already did.
- New prompt version **`rerank.v3`** (default): the model returns only its **top 10** IDs (the
  code appends the other candidates in hybrid order, as it always has for left-out IDs), with
  reasons for the **top 5**, at most 12 words each. `max_tokens` 800, reasons capped at 100
  characters.
- **Timeout 4 s.** Measured calls take 2.0–2.7 s; 2 s left no room for provider variance, and
  4 s still keeps a slow model from holding a search for long. No retries; the fallback is the
  retry.

## Consequences

- The README's "< 2.5 s" target becomes a measured 2.0–2.7 s on spot checks, with a 4 s cap.
  The eval set will give the real p50/p95.
- Cost per search is about $0.0008–0.0009 (≈ $0.85 per 1,000) at measured token counts:
  input dominates now that output is short. The $1.00 daily cap covers roughly 1,100
  reranked searches.
- Positions 11–20 are no longer reordered by the model. Shoppers see the first page (10
  results) ordered by the rerank; the rest follow in hybrid order.
- `rerank.v2` stays in the repo for history; its eval results, if anyone runs them, are not
  comparable to v3.
- Lesson recorded: check `usage.completion_tokens_details.reasoning_tokens` whenever a route
  or model changes.
