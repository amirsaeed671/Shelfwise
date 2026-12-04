"""Input validation and per-IP rate limiting for /search.

The client IP is used only as an in-memory rate-limit key. It is never logged or stored.
"""

from __future__ import annotations

import re
import threading
import time
import unicodedata
from collections import deque

# Letters and digits in any script, spaces, and the punctuation people use in product
# searches ("50% cocoa", "b12", "sugar-free", "kids' snacks", "under £2"). Everything else
# (control characters, markup, emoji, braces, backticks) is rejected.
_ALLOWED = re.compile(r"^[\w\s.,'’\"%&+\-/()!?:;#°£$€*]+$", re.UNICODE)


class InvalidQueryError(ValueError):
    pass


def clean_query(raw: str, max_chars: int = 200) -> str:
    text = unicodedata.normalize("NFKC", raw or "")
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) < 2:
        raise InvalidQueryError("Type at least 2 characters.")
    if len(text) > max_chars:
        raise InvalidQueryError(f"Keep it under {max_chars} characters.")
    if not _ALLOWED.match(text):
        raise InvalidQueryError("Use letters, numbers and basic punctuation only.")
    if not any(c.isalnum() for c in text):
        raise InvalidQueryError("Type at least one letter or number.")
    return text


class RateLimiter:
    """Sliding one-minute window per key. In-process: fine for a single API instance."""

    def __init__(self, per_minute: int, window_s: float = 60.0) -> None:
        self.per_minute = per_minute
        self.window_s = window_s
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()
        self._last_sweep = time.monotonic()

    def allow(self, key: str, now: float | None = None) -> tuple[bool, float]:
        """Return (allowed, seconds until the next request would be allowed)."""
        now = time.monotonic() if now is None else now
        with self._lock:
            if now - self._last_sweep > self.window_s:
                self._sweep(now)
            hits = self._hits.setdefault(key, deque())
            while hits and now - hits[0] >= self.window_s:
                hits.popleft()
            if len(hits) >= self.per_minute:
                return False, self.window_s - (now - hits[0])
            hits.append(now)
            return True, 0.0

    def _sweep(self, now: float) -> None:
        for key in [k for k, v in self._hits.items() if not v or now - v[-1] >= self.window_s]:
            del self._hits[key]
        self._last_sweep = now
