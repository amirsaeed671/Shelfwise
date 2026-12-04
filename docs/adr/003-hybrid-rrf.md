# ADR-003: Hybrid BM25 + vectors with Reciprocal Rank Fusion, not vectors alone

**Status:** Accepted · 2026-12-04

## Context

Shoppers type product names ("tortilla chips"), constraints ("no added sugar"), goals
("help me sleep") and typos ("protien"). Keyword search is precise on names and brands but
blind to meaning and typos. Vector search handles meaning and typos but blurs exact terms and
cannot do negation: "sleep supplement without melatonin" returns melatonin, because the
vector for the query sits right next to it.

Postgres's built-in `ts_rank` is not BM25: it has no inverse document frequency and weak
length normalisation, so common words dominate.

## Decision

1. **Real Okapi BM25 in Postgres** (k1 = 1.2, b = 0.75), with field weights: name ×3;
   brand, categories and labels ×2; ingredients ×1. Per-term, per-product weights are
   precomputed at load time into `bm25_postings.weight`, so a query is a `SUM` over an
   index lookup. This took BM25 from about 480 ms to 1–65 ms with identical rankings.
2. **Vector search** over the top 50 by cosine distance: an exact scan by default (about
   20 ms, identical on every database), or the HNSW index with `ef_search` = 2k when the
   catalogue grows (`SHELFWISE_VECTOR_EXACT=false`).
3. **Reciprocal Rank Fusion**: score = Σ 1 / (60 + rank) over both lists, depth 50 each,
   top 20 returned. Ties break on best single rank, then ID, so results are deterministic.

RRF uses ranks, not scores, so the two retrievers need no calibration against each other.

## Consequences

On the 60-query eval set (nDCG@10):

| | plain | constraint | intent | misspelled | all |
|---|---|---|---|---|---|
| BM25 | **0.93** | 0.63 | 0.47 | 0.46 | 0.62 |
| Vector | 0.88 | 0.58 | 0.53 | **0.65** | 0.66 |
| Hybrid (RRF) | 0.92 | **0.64** | **0.57** | 0.63 | **0.69** |

- The hybrid is never the worst and is best overall: +0.07 over BM25 and +0.03 over vectors.
- Neither retriever understands negation or numeric limits ("under 200 kcal"). Those queries
  stay weak until the rerank step, which sees the nutrition facts.
- Misspelled queries do a little worse in the hybrid than in vectors alone, because BM25
  adds noise when it matches only the correctly spelled words. A trigram or spelling layer
  is a v2 option.
- The BM25 index must be rebuilt when products change (about 25 s for the full snapshot).
