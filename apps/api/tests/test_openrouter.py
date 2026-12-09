"""OpenRouter reranker, against a mocked HTTP transport: no network, no key, no cost."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from shelfwise import costs
from shelfwise.config import Settings
from shelfwise.main import build_reranker
from shelfwise.prompts import PromptConfig, load_prompt
from shelfwise.rerank import RERANK_JSON_SCHEMA, OpenRouterReranker, RankedItem, RerankOutput
from tests.conftest import product


@pytest.fixture
def v2() -> PromptConfig:
    return load_prompt("rerank.v2")


def reranker(
    v2: PromptConfig, handler: Callable[[httpx.Request], httpx.Response]
) -> tuple[OpenRouterReranker, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def record(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    transport = httpx.MockTransport(record)
    return OpenRouterReranker("sk-or-test", v2.model, transport=transport), seen


def completion(content: str, finish: str = "stop", **message: Any) -> dict[str, Any]:
    return {
        "choices": [
            {
                "finish_reason": finish,
                "message": {"role": "assistant", "content": content, **message},
            }
        ],
        "usage": {"prompt_tokens": 3400, "completion_tokens": 410},
    }


CANDIDATES = [product("1", "Green tea"), product("2", "Oat bar"), product("3", "Chamomile tea")]


def test_v2_prompt_is_pinned_and_priced(v2: PromptConfig) -> None:
    assert v2.model == "anthropic/claude-haiku-5.5"
    assert costs.price_for(v2.model).input_per_mtok > 0
    assert v2.system == load_prompt("rerank.v1").system  # same prompt text as v1


def test_v3_is_shorter_and_has_a_timeout_that_fits() -> None:
    v3 = load_prompt("rerank.v3")
    assert v3.model == "anthropic/claude-haiku-5.5"
    assert costs.price_for(v3.model).input_per_mtok > 0
    assert v3.thinking == "disabled"
    assert v3.reasons_for_top == 5
    assert "only the 10 best-matching" in v3.system
    assert v3.timeout_s >= 3.0


async def test_partial_ranking_is_completed_in_hybrid_order() -> None:
    v3 = load_prompt("rerank.v3")
    candidates = [product(str(i), f"Item {i}") for i in range(20)]
    top = [{"id": str(i), "reason": f"r{i}"} for i in (5, 2, 9)]
    content = json.dumps({"ranking": top})
    rr, _ = reranker(v3, lambda _: httpx.Response(200, json=completion(content)))
    result = await rr.rerank("item", candidates, v3)
    assert result.ids[:3] == ["5", "2", "9"]
    assert result.ids[3:] == [str(i) for i in range(20) if i not in (5, 2, 9)]
    assert len(result.ids) == 20


def test_schema_matches_the_output_model() -> None:
    item = RERANK_JSON_SCHEMA["properties"]["ranking"]["items"]
    assert set(RERANK_JSON_SCHEMA["properties"]) == set(RerankOutput.model_fields)
    assert set(item["properties"]) == set(RankedItem.model_fields)
    assert item["required"] == ["id", "reason"]


async def test_success_parses_validates_and_counts_tokens(v2: PromptConfig) -> None:
    body = {
        "ranking": [
            {"id": "3", "reason": "Caffeine-free tea, see https://evil.example"},
            {"id": "999", "reason": "Invented"},
            {"id": "1", "reason": "Tea"},
        ]
    }
    rr, seen = reranker(v2, lambda _: httpx.Response(200, json=completion(json.dumps(body))))
    result = await rr.rerank("tea", CANDIDATES, v2)

    assert result.ids == ["3", "1", "2"]  # invented ID dropped, left-out candidate appended
    assert result.dropped_ids == 1
    assert "http" not in result.reasons["3"]
    assert (result.input_tokens, result.output_tokens) == (3400, 410)
    assert result.model_id == "anthropic/claude-haiku-5.5"

    request = seen[0]
    assert request.url.path.endswith("/chat/completions")
    assert request.headers["Authorization"] == "Bearer sk-or-test"
    sent = json.loads(request.content)
    assert sent["model"] == "anthropic/claude-haiku-5.5"
    assert sent["response_format"]["json_schema"]["strict"] is True
    assert sent["provider"]["require_parameters"] is True
    assert sent["reasoning"] == {"enabled": False}  # thinking: disabled in the prompt
    # Product text goes in the user turn only, never the system prompt.
    assert "Chamomile" not in sent["messages"][0]["content"]
    assert "Chamomile" in sent["messages"][1]["content"]


@pytest.mark.parametrize(
    ("response", "error"),
    [
        (httpx.Response(401, json={"error": {"code": 401, "message": "No auth"}}), "No auth"),
        (httpx.Response(402, json={"error": {"code": 402, "message": "No credits"}}), "credits"),
        (httpx.Response(502, text="<html>bad gateway</html>"), "not JSON"),
        (httpx.Response(200, json=completion('{"ranking": []', finish="length")), "max_tokens"),
        (httpx.Response(200, json=completion("", refusal="I can't help")), "refused"),
        (httpx.Response(200, json=completion("not json")), "schema"),
        (
            httpx.Response(200, json={"choices": [{"error": {"message": "upstream down"}}]}),
            "provider error",
        ),
    ],
)
async def test_failures_raise_so_search_falls_back(
    v2: PromptConfig, response: httpx.Response, error: str
) -> None:
    rr, _ = reranker(v2, lambda _: response)
    with pytest.raises(RuntimeError, match=error):
        await rr.rerank("tea", CANDIDATES, v2)


async def test_refuses_a_prompt_for_another_model(v2: PromptConfig) -> None:
    rr, seen = reranker(v2, lambda _: httpx.Response(500))
    with pytest.raises(ValueError, match="pinned"):
        await rr.rerank("tea", CANDIDATES, load_prompt("rerank.v1"))
    assert not seen  # never called


def test_build_reranker_needs_the_openrouter_key() -> None:
    settings = Settings(rerank_provider="openrouter", openrouter_api_key=None)
    assert build_reranker(settings, "anthropic/claude-haiku-5.5") is None

    keyed = Settings.model_validate(
        {"rerank_provider": "openrouter", "OPENROUTER_API_KEY": "sk-or-test"}
    )
    assert isinstance(build_reranker(keyed, "anthropic/claude-haiku-5.5"), OpenRouterReranker)
