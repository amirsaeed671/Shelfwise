"""Token -> dollar prices, keyed by exact model ID.

Update this table whenever a prompt pins a new model, and re-check the date. A model ID
that isn't listed here is refused by the reranker: we never call a model we can't price.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class Price:
    input_per_mtok: Decimal
    output_per_mtok: Decimal
    checked: str  # date the price was last checked against the provider's price list
    source: str


PRICES: dict[str, Price] = {
    # Anthropic list price for prompts up to 100K tokens (ours are ~3K).
    "claude-haiku-5-5": Price(
        Decimal("0.10"), Decimal("0.50"), "2026-12-04", "Anthropic API model table"
    ),
    "claude-sonnet-5-5": Price(
        Decimal("2.00"), Decimal("10.00"), "2026-12-04", "Anthropic API model table"
    ),
    # OpenRouter's per-token price for the same model (its models API). Excludes OpenRouter's
    # fee on buying credits, which is charged up front rather than per call.
    "anthropic/claude-haiku-5.5": Price(
        Decimal("0.10"), Decimal("0.50"), "2026-12-09", "OpenRouter models API"
    ),
    "anthropic/claude-sonnet-5.5": Price(
        Decimal("2.00"), Decimal("10.00"), "2026-12-09", "OpenRouter models API"
    ),
    # The fake reranker used in tests and offline evals: free, but logged like a real model.
    "fake": Price(Decimal("0"), Decimal("0"), "2026-12-04", "test double"),
}


class UnknownModelError(KeyError):
    pass


def price_for(model_id: str) -> Price:
    try:
        return PRICES[model_id]
    except KeyError as exc:
        raise UnknownModelError(f"no price for model {model_id!r}; add it to costs.py") from exc


def cost_usd(model_id: str, input_tokens: int, output_tokens: int) -> Decimal:
    price = price_for(model_id)
    return (
        Decimal(input_tokens) * price.input_per_mtok
        + Decimal(output_tokens) * price.output_per_mtok
    ) / Decimal(1_000_000)


def worst_case_cost_usd(model_id: str, input_chars: int, max_output_tokens: int) -> Decimal:
    """Upper bound on a call's cost before making it, for the budget check.

    Assumes ~3 characters per token for the input, which overestimates for English text.
    """
    return cost_usd(model_id, input_chars // 3 + 1, max_output_tokens)
