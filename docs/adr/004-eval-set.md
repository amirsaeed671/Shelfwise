# ADR-004: How the eval set was built, labelled, and its biases

**Status:** Accepted · 2026-12-04

## Context

"The rerank is better" needs a number, and the number needs to be one CI can recompute on
every change. Without a fixed, labelled query set, every prompt or retrieval tweak is
judged by eyeballing a handful of searches.

## Decision

- **60 queries** in `evals/queries.jsonl`, 15 each of four types: plain, constraint
  (often a negation or a numeric limit), intent (a goal, not a product) and misspelled.
  The plan's target was about 150; its risk table allows shipping with 60 first, which is
  what this is.
- **Pooling.** For each query we graded the union of the BM25 top 20, the vector top 20
  and the hybrid top 20 (`evals/pool.py`, pools in `evals/pools.json`): on average 37
  products per query, 2,245 judgements in total. The pools were extended twice, each time a
  retrieval change surfaced unjudged products (`pool.py --extend`, `q001+` lines in
  `grades.txt`).
- **Graded labels, 0–3:** 3 is exactly what was asked and meets every stated constraint;
  2 is a good answer (right type, a constraint unknown or slightly off); 1 is related; 0 is
  irrelevant *or contains something the query explicitly excludes* (melatonin for "no
  melatonin", nuts for "nut free"). Grades live in `evals/grades.txt` as a compact,
  reviewable diff and are merged into `queries.jsonl` by `evals/label.py`.
- **Metrics:** nDCG@10 (gain 2^grade − 1) as the primary metric; MRR and recall@20 at
  grade ≥ 2; and for every run p50/p95 latency, cost per 1,000 queries and the share of
  top-10 results that were never judged (`unjudged@10`).
- **Results** are written to `evals/results/<timestamp>-<mode>.json` with the git SHA,
  prompt version, model ID and embedding model. `evals/baseline.json` is committed; CI fails
  if nDCG@10 drops more than 0.02 below it.

## Consequences and known biases

- **The labels were drafted by an AI model (Claude), not by people.** The repository owner
  set the rubric and spot-checks, but most grades were model judgements. A model grading
  relevance may agree with a model ranking relevance more than shoppers would, so **any
  rerank gain measured here is an upper bound** until people re-label a sample. Next step:
  2–3 people independently label 30 queries; report agreement (weighted kappa) and the
  rerank gain on human labels only.
- **Pool bias.** Products no pooled system retrieved are unjudged and score 0. A new
  retriever that finds good unseen products will look worse than it is. `unjudged@10` is
  reported on every run so this is visible; re-pool with `pool.py --extend` and grade.
- **Small set.** With 60 queries, a difference of about 0.02 nDCG@10 is within noise, which
  is why the gate tolerates it. Per-type numbers rest on 15 queries each.
- **Two queries have very few good answers** in the catalogue (q016 "low calorie snack
  under 200 kcal with no added sugar" has 1 product graded ≥ 2; q024 "sugar free multivitamin
  gummies" has 1). They are kept: a search that can't find the one right answer should lose
  points.
- **Crowd-sourced data.** Open Food Facts nutrition and allergen fields are sometimes
  missing or wrong; grades follow the data as published, so a mislabelled product can be
  graded "right" for the wrong reason.
- **Snapshot-bound.** Labels refer to product IDs in this snapshot. A new snapshot needs
  re-pooling.
