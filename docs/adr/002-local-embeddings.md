# ADR-002: A local open embedding model instead of a hosted embeddings API

**Status:** Accepted · 2026-12-04

## Context

Vector search needs an embedding for every product (once) and for every query (each search).
A hosted embeddings API adds a per-query cost, a second key, a second outage path and a
network round trip on the hot path. The project's cost story is meant to be about the one
model call that buys quality (the rerank), not about plumbing.

## Decision

Embed with **BAAI/bge-small-en-v1.5** (384 dimensions), run locally on CPU through
**fastembed** (ONNX Runtime). The plan suggested sentence-transformers; fastembed runs the
same model without PyTorch, which keeps the API image around 1 GB smaller and starts faster.

- Queries get bge's retrieval instruction prefix; documents don't, as the model card says.
- The text embedded per product is defined in one function, `embeddings.product_text()`.
- The model ID, library version and query prefix are recorded in `embedding_models`.
- The data snapshot ships the vectors (float16, 16 MB), each with a hash of the text it was
  computed from. A fresh load takes about a minute instead of about 14, and any product whose
  text changed is re-embedded automatically.
- The Docker image bakes the model in, so the API needs no network at runtime.

## Consequences

- No embedding cost and no embedding outages. Query embedding takes about 5–10 ms on CPU.
- A small model is weaker on intent queries than a large hosted one. The evals show it:
  vector-only scores 0.50 nDCG@10 on intent queries against 0.88 on plain ones. That gap is
  the reranker's job.
- Changing the model or `product_text()` means re-embedding everything and re-running the
  evals. The hash check makes stale vectors visible rather than silent.
- float16 storage changes cosine similarity by less than 1e-6, which is well below ranking
  noise.
