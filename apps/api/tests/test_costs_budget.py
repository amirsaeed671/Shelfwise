from decimal import Decimal

import pytest

from shelfwise import budget, costs
from shelfwise.prompts import PromptConfig


def test_cost_matches_price_table() -> None:
    # 3,000 input + 600 output tokens on Haiku 5.5 at $0.10 / $0.50 per MTok.
    assert costs.cost_usd("claude-haiku-5-5", 3000, 600) == Decimal("0.0006")


def test_unknown_model_is_refused() -> None:
    with pytest.raises(costs.UnknownModelError):
        costs.cost_usd("claude-made-up", 1, 1)


def test_prompt_model_is_priced(prompt: PromptConfig) -> None:
    assert prompt.model in costs.PRICES


def test_worst_case_is_an_upper_bound() -> None:
    chars = 12_000
    assert costs.worst_case_cost_usd("claude-haiku-5-5", chars, 1200) >= costs.cost_usd(
        "claude-haiku-5-5", chars // 4, 1200
    )


@pytest.mark.parametrize(
    "cap, spent, needed, allowed",
    [
        (1.0, "0", "0.001", True),
        (1.0, "0.999", "0.001", True),  # exactly at the cap is allowed
        (1.0, "0.9995", "0.001", False),  # the last call would exceed it
        (0.0, "0", "0", False),  # cap 0 disables the rerank
    ],
)
def test_budget_check(cap: float, spent: str, needed: str, allowed: bool) -> None:
    result = budget.check(cap, Decimal(needed), spent_usd=Decimal(spent))
    assert result.allowed is allowed
