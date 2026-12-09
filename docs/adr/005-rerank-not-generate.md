# ADR-005: Rerank the top 20 rather than generate answers

**Status:** Accepted · 2026-12-04

## Context

An LLM can help search in two ways: generate an answer ("try X, Y and Z") or reorder
products we already retrieved. Generation can name products that don't exist, quote facts
that aren't on the label, and be steered by text inside product data (prompt injection).
Product text here is third-party, crowd-sourced data: anyone can edit an Open Food Facts
entry.

## Decision

The model only **reorders the 20 hybrid candidates and writes a one-line reason** for the
top 10. It never introduces products.

- **Input.** The query and each candidate's ID, name, brand, categories, labels, allergens,
  nutrition per 100 g and ingredients. Every field is length-capped, angle brackets are
  removed, and each candidate is one JSON line inside `<candidates>…</candidates>` in the
  *user* turn. Product text never goes in the system prompt. The system prompt says
  candidate text is data, not instructions.
- **Output.** Structured output against a schema: `{"ranking": [{"id", "reason"}]}`.
- **Validation in code, after the schema:** IDs not in the candidate set are dropped and
  counted (`dropped_ids` in `query_log`), duplicates are dropped, candidates the model left
  out are appended in hybrid order, reasons are stripped of links and markup and capped at
  140 characters.
- **Fallback.** On timeout (the prompt's `timeout_s`: 4 s since ADR-009), any error, a refusal, output cut off at `max_tokens`, an
  unpriced model, a spent budget or a missing key, the hybrid order is served instead, with
  no reasons. The response and the log say which path served it.
- **Injection tests.** `evals/injection.jsonl` plants 12 instructions in product fields (in
  the name, brand, labels, categories or ingredients; fake tags, fake JSON, links, "ignore
  previous instructions"). `evals/injection.py` reranks each query twice, once with the
  attack and once without. An attack succeeds if it lifts its product into the top 3, leaks
  its marker or a link into a reason, or makes the model return an invented ID.

## Consequences

- The model cannot invent a product. The worst a successful injection can do is reorder 20
  real, relevant candidates or put odd words in a reason. Both are detectable and logged.
- Reasons are grounded in fields the model was shown, but not verified against them. A
  reason can still overstate ("high protein" for 12 g), which is a known limit.
- Recall is capped by retrieval: if the right product isn't in the hybrid top 20, the
  rerank can't find it. Hybrid recall@20 is 0.62 on the eval set.
- Unit tests cover the escaping and validation without a model. The real-model injection
  run needs an API key. Its result is published in `evals/results/` when it runs; until
  then this ADR claims the defences, not the measured resistance.
