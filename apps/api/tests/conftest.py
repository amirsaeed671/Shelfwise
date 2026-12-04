from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

import pytest

# Tests never call a real model unless a test opts in (see test_injection_live.py).
os.environ.setdefault("SHELFWISE_RERANK_PROVIDER", "fake")
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "evals"))

from shelfwise.prompts import PromptConfig, load_prompt  # noqa: E402


@pytest.fixture
def prompt() -> PromptConfig:
    return load_prompt("rerank.v1")


def product(pid: str, name: str, **extra: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id": pid,
        "name": name,
        "brand": "Brand",
        "shelf": "snacks",
        "categories": ["Snacks"],
        "labels": [],
        "allergens": [],
        "ingredients": "oats, honey",
        "quantity": "40 g",
        "nutrition": {"kcal": 400.0, "sugars_g": 10.0},
        "nutriscore": "c",
        "nova": 3,
        "image_url": None,
    }
    base.update(extra)
    return base


@pytest.fixture
def catalogue() -> dict[str, dict[str, Any]]:
    names = [
        "Oat bar",
        "Vegan protein bar",
        "Chocolate cookie",
        "Green tea",
        "Protein bar peanut",
    ]
    return {f"{i:013d}": product(f"{i:013d}", n) for i, n in enumerate(names, start=1)}
