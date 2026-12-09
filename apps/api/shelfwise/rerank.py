"""Step 2 of a search: rerank the top candidates with an LLM.

The model may only *reorder* candidates we already retrieved; it cannot add products.
Its output is schema-checked (structured outputs), then validated again here:
- any ID that isn't one of the candidates is dropped (and counted),
- duplicates are dropped,
- candidates the model left out are appended in their original (hybrid) order,
- reasons are trimmed to one line, stripped of links, and capped in length.

Product text is untrusted third-party data. It goes in the user turn, JSON-encoded, inside
<candidates> tags, with every field length-capped and angle brackets removed so it can't
close the tag. It never goes in the system prompt. See docs/adr/005-rerank-not-generate.md.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx
from pydantic import BaseModel, Field, ValidationError

from shelfwise.prompts import PromptConfig


class RankedItem(BaseModel):
    id: str = Field(description="A candidate ID, copied exactly")
    reason: str = Field(description="Why it matches, or empty")


class RerankOutput(BaseModel):
    ranking: list[RankedItem]


@dataclass
class RerankResult:
    ids: list[str]
    reasons: dict[str, str]
    model_id: str
    input_tokens: int = 0
    output_tokens: int = 0
    dropped_ids: int = 0
    latency_ms: float = 0.0
    raw: dict[str, Any] = field(default_factory=dict)


class Reranker(Protocol):
    model_id: str

    async def rerank(
        self, query: str, candidates: list[dict[str, Any]], prompt: PromptConfig
    ) -> RerankResult: ...


# ---------------------------------------------------------------------------------------
# Prompt input


_URL_RE = re.compile(r"(https?://|www\.)\S+", re.IGNORECASE)
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def _clean(text: str | None, cap: int) -> str:
    """Make third-party text safe to embed: one line, no tag delimiters, capped."""
    if not text:
        return ""
    text = _CONTROL_RE.sub(" ", text).replace("<", " ").replace(">", " ")
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= cap else text[: cap - 1].rstrip() + "…"


def _nutrition_summary(nutrition: dict[str, Any]) -> str:
    labels = [
        ("kcal", "kcal", ""),
        ("sugars_g", "sugars", "g"),
        ("added_sugars_g", "added sugars", "g"),
        ("protein_g", "protein", "g"),
        ("fat_g", "fat", "g"),
        ("fiber_g", "fibre", "g"),
        ("salt_g", "salt", "g"),
        ("caffeine_g", "caffeine", "g"),
    ]
    parts = [f"{name} {nutrition[key]:g}{unit}" for key, name, unit in labels if key in nutrition]
    return ", ".join(parts)


def candidate_payload(product: dict[str, Any], caps: dict[str, int]) -> dict[str, str]:
    return {
        "id": product["id"],
        "name": _clean(product.get("name"), caps.get("name", 120)),
        "brand": _clean(product.get("brand"), caps.get("brand", 60)),
        "categories": _clean(
            ", ".join(product.get("categories") or []), caps.get("categories", 160)
        ),
        "labels": _clean(", ".join(product.get("labels") or []), caps.get("labels", 160)),
        "allergens": _clean(", ".join(product.get("allergens") or []), caps.get("allergens", 100)),
        "nutrition_per_100g": _nutrition_summary(product.get("nutrition") or {}),
        "ingredients": _clean(product.get("ingredients"), caps.get("ingredients", 280)),
    }


def build_user_message(query: str, candidates: list[dict[str, Any]], prompt: PromptConfig) -> str:
    lines = [
        json.dumps(candidate_payload(c, prompt.field_caps), ensure_ascii=False) for c in candidates
    ]
    return (
        f"<query>{json.dumps(_clean(query, 300), ensure_ascii=False)}</query>\n\n"
        f"<candidates>\n" + "\n".join(lines) + "\n</candidates>"
    )


# ---------------------------------------------------------------------------------------
# Output validation


def clean_reason(reason: str, max_chars: int) -> str:
    reason = _URL_RE.sub("", reason or "")
    return _clean(reason, max_chars)


def validate_ranking(
    items: list[RankedItem], candidate_ids: list[str], prompt: PromptConfig
) -> tuple[list[str], dict[str, str], int]:
    """Return (ordered IDs, reasons by ID, number of invalid IDs dropped)."""
    allowed = set(candidate_ids)
    ordered: list[str] = []
    reasons: dict[str, str] = {}
    dropped = 0
    for item in items:
        pid = item.id.strip()
        if pid not in allowed:
            dropped += 1
            continue
        if pid in reasons:
            continue  # duplicate: keep the first (higher) position
        ordered.append(pid)
        reason = clean_reason(item.reason, prompt.max_reason_chars)
        reasons[pid] = reason if len(ordered) <= prompt.reasons_for_top else ""
    # The model may leave candidates out. Keep them, after the ranked ones, in hybrid order.
    for pid in candidate_ids:
        if pid not in reasons:
            ordered.append(pid)
            reasons[pid] = ""
    return ordered, reasons, dropped


# ---------------------------------------------------------------------------------------
# Rerankers


class AnthropicReranker:
    def __init__(self, api_key: str, model_id: str) -> None:
        from anthropic import AsyncAnthropic  # noqa: PLC0415

        # No SDK retries: a retry can't fit inside a 2 s budget; we fall back instead.
        self.client = AsyncAnthropic(api_key=api_key, max_retries=0)
        self.model_id = model_id

    async def rerank(
        self, query: str, candidates: list[dict[str, Any]], prompt: PromptConfig
    ) -> RerankResult:
        if prompt.model != self.model_id:
            raise ValueError(f"reranker is pinned to {self.model_id}, prompt wants {prompt.model}")
        started = time.perf_counter()
        response = await self.client.messages.parse(
            model=prompt.model,
            max_tokens=prompt.max_tokens,
            system=prompt.system,
            messages=[{"role": "user", "content": build_user_message(query, candidates, prompt)}],
            output_format=RerankOutput,
            output_config={"effort": prompt.effort},  # type: ignore[arg-type]
            thinking={"type": prompt.thinking},  # type: ignore[arg-type]
            timeout=prompt.timeout_s,
        )
        latency_ms = (time.perf_counter() - started) * 1000
        if response.stop_reason == "refusal":
            raise RuntimeError("model refused the rerank request")
        if response.stop_reason == "max_tokens":
            raise RuntimeError("rerank output hit max_tokens")
        parsed = response.parsed_output
        if parsed is None:
            raise RuntimeError("rerank output did not match the schema")
        ids, reasons, dropped = validate_ranking(
            parsed.ranking, [c["id"] for c in candidates], prompt
        )
        return RerankResult(
            ids=ids,
            reasons=reasons,
            model_id=prompt.model,
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
            dropped_ids=dropped,
            latency_ms=latency_ms,
        )


# JSON schema for OpenRouter's strict structured output. Written out by hand (no $refs,
# additionalProperties false, every field required) because strict mode needs exactly that;
# tests check it stays in step with RerankOutput.
RERANK_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "ranking": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string", "description": "A candidate ID, copied exactly"},
                    "reason": {"type": "string", "description": "Why it matches, or empty"},
                },
                "required": ["id", "reason"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["ranking"],
    "additionalProperties": False,
}


class OpenRouterReranker:
    """Rerank through OpenRouter's OpenAI-compatible chat completions API.

    Same contract as AnthropicReranker: pinned model, strict JSON schema output, no retries
    (the hybrid fallback is the retry), and every failure raised so search.py falls back.
    ``provider.require_parameters`` makes OpenRouter route only to providers that honour the
    schema, instead of silently dropping it.
    """

    def __init__(
        self,
        api_key: str,
        model_id: str,
        base_url: str = "https://openrouter.ai/api/v1",
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.model_id = model_id
        self.client = httpx.AsyncClient(
            base_url=base_url,
            headers={
                "Authorization": f"Bearer {api_key}",
                # Optional OpenRouter attribution headers.
                "HTTP-Referer": "https://github.com/amirsaeed671/Shelfwise",
                "X-Title": "Shelfwise",
            },
            transport=transport,
        )

    def request_body(
        self, query: str, candidates: list[dict[str, Any]], prompt: PromptConfig
    ) -> dict[str, Any]:
        return {
            "model": prompt.model,
            "max_tokens": prompt.max_tokens,
            "messages": [
                {"role": "system", "content": prompt.system},
                {"role": "user", "content": build_user_message(query, candidates, prompt)},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "rerank", "strict": True, "schema": RERANK_JSON_SCHEMA},
            },
            # OpenRouter turns reasoning on by default for this model; left on, it added
            # 700-1,000 hidden output tokens and 3 s to every call (ADR-009).
            "reasoning": {"enabled": prompt.thinking != "disabled"},
            "provider": {"require_parameters": True},
        }

    async def rerank(
        self, query: str, candidates: list[dict[str, Any]], prompt: PromptConfig
    ) -> RerankResult:
        if prompt.model != self.model_id:
            raise ValueError(f"reranker is pinned to {self.model_id}, prompt wants {prompt.model}")
        started = time.perf_counter()
        response = await self.client.post(
            "/chat/completions",
            json=self.request_body(query, candidates, prompt),
            timeout=prompt.timeout_s,
        )
        latency_ms = (time.perf_counter() - started) * 1000
        try:
            data = response.json()
        except ValueError as exc:
            status = response.status_code
            raise RuntimeError(f"OpenRouter returned HTTP {status}, not JSON") from exc
        if response.status_code != 200 or "error" in data:
            error = data.get("error") or {}
            message = error.get("message", "unknown error") if isinstance(error, dict) else error
            raise RuntimeError(f"OpenRouter error (HTTP {response.status_code}): {message}")
        choice = (data.get("choices") or [{}])[0]
        if choice.get("error"):
            raise RuntimeError(f"OpenRouter provider error: {choice['error']}")
        message = choice.get("message") or {}
        if message.get("refusal"):
            raise RuntimeError("model refused the rerank request")
        if choice.get("finish_reason") == "length":
            raise RuntimeError("rerank output hit max_tokens")
        try:
            parsed = RerankOutput.model_validate_json(message.get("content") or "")
        except ValidationError as exc:
            raise RuntimeError("rerank output did not match the schema") from exc
        ids, reasons, dropped = validate_ranking(
            parsed.ranking, [c["id"] for c in candidates], prompt
        )
        usage = data.get("usage") or {}
        return RerankResult(
            ids=ids,
            reasons=reasons,
            model_id=prompt.model,
            input_tokens=int(usage.get("prompt_tokens", 0)),
            output_tokens=int(usage.get("completion_tokens", 0)),
            dropped_ids=dropped,
            latency_ms=latency_ms,
        )


class FakeReranker:
    """Deterministic stand-in for tests, E2E and offline runs. Costs nothing.

    Ranks candidates by how many query words appear in the name, keeping hybrid order
    for ties. ``mode`` simulates failures: "timeout" sleeps past the deadline, "error" raises,
    "bad-ids" returns invented IDs to exercise validation.
    """

    model_id = "fake"

    def __init__(self, mode: str = "ok", delay_s: float = 0.0) -> None:
        self.mode = mode
        self.delay_s = delay_s

    async def rerank(
        self, query: str, candidates: list[dict[str, Any]], prompt: PromptConfig
    ) -> RerankResult:
        if self.mode == "timeout":
            await asyncio.sleep(prompt.timeout_s + 5)
        if self.mode == "error":
            raise RuntimeError("fake reranker error")
        if self.delay_s:
            await asyncio.sleep(self.delay_s)
        words = {w for w in re.findall(r"[a-z0-9]+", query.lower()) if len(w) > 2}
        scored = sorted(
            enumerate(candidates),
            key=lambda ic: (-sum(w in ic[1]["name"].lower() for w in words), ic[0]),
        )
        items = [
            RankedItem(id=c["id"], reason=f"{c['name']} matches your search.") for _, c in scored
        ]
        if self.mode == "bad-ids":
            items.insert(0, RankedItem(id="0000000000000", reason="Invented product"))
        ids, reasons, dropped = validate_ranking(items, [c["id"] for c in candidates], prompt)
        user_message = build_user_message(query, candidates, prompt)
        return RerankResult(
            ids=ids,
            reasons=reasons,
            model_id=self.model_id,
            input_tokens=(len(prompt.system) + len(user_message)) // 4,
            output_tokens=sum(len(r) for r in reasons.values()) // 4 + 8 * len(ids),
            dropped_ids=dropped,
        )
