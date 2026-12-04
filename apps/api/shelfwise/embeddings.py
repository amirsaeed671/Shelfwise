"""Local embeddings: BAAI/bge-small-en-v1.5 (ONNX, via fastembed). No API key, no per-query cost.

See docs/adr/002-local-embeddings.md.
"""

from __future__ import annotations

from collections.abc import Iterable
from functools import lru_cache
from typing import Any

import numpy as np

MODEL_ID = "BAAI/bge-small-en-v1.5"
DIM = 384
# bge v1.5 is trained with this instruction on the query side only (documents get none).
QUERY_INSTRUCTION = "Represent this sentence for searching relevant passages: "


@lru_cache(maxsize=1)
def _model() -> Any:
    from fastembed import TextEmbedding  # noqa: PLC0415 - heavy import, load lazily

    return TextEmbedding(MODEL_ID)


def library_version() -> str:
    import fastembed  # noqa: PLC0415

    return f"fastembed {fastembed.__version__}"


def product_text(p: dict[str, Any]) -> str:
    """The text we embed for a product. Changing this means re-embedding everything."""
    parts = [p["name"]]
    if p.get("brand"):
        parts.append(f"Brand: {p['brand']}")
    if p.get("categories"):
        parts.append("Categories: " + ", ".join(p["categories"][:6]))
    if p.get("labels"):
        parts.append("Labels: " + ", ".join(p["labels"][:8]))
    if p.get("ingredients"):
        parts.append("Ingredients: " + p["ingredients"][:300])
    return ". ".join(parts)


def embed_documents(texts: Iterable[str], batch_size: int = 128) -> Iterable[np.ndarray]:
    vectors: Iterable[np.ndarray] = _model().embed(list(texts), batch_size=batch_size)
    return vectors


def embed_query(query: str) -> np.ndarray:
    vec: np.ndarray = next(iter(_model().embed([QUERY_INSTRUCTION + query])))
    return vec


def warm_up() -> None:
    embed_query("warm up")
