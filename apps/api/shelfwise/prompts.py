"""Load versioned prompts from prompts/<version>.yaml + .md."""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import yaml

from shelfwise.config import get_settings


@dataclass(frozen=True)
class PromptConfig:
    version: str
    model: str
    system: str
    max_tokens: int
    effort: str
    thinking: str
    timeout_s: float
    reasons_for_top: int
    max_reason_chars: int
    field_caps: dict[str, int] = field(default_factory=dict)


@lru_cache
def load_prompt(version: str | None = None, prompts_dir: Path | None = None) -> PromptConfig:
    settings = get_settings()
    version = version or settings.prompt_version
    directory = prompts_dir or settings.prompts_dir
    meta = yaml.safe_load((directory / f"{version}.yaml").read_text())
    if meta["version"] != version:
        raise ValueError(f"{version}.yaml declares version {meta['version']!r}")
    text = (directory / meta["prompt_file"]).read_text().strip()
    reasons_for_top = int(meta["reasons_for_top"])
    return PromptConfig(
        version=version,
        model=str(meta["model"]),
        system=text.replace("{reasons_for_top}", str(reasons_for_top)),
        max_tokens=int(meta["max_tokens"]),
        effort=str(meta["effort"]),
        thinking=str(meta["thinking"]),
        timeout_s=float(meta.get("timeout_s", settings.rerank_timeout_s)),
        reasons_for_top=reasons_for_top,
        max_reason_chars=int(meta["max_reason_chars"]),
        field_caps={str(k): int(v) for k, v in meta["field_caps"].items()},
    )
