import pytest

from shelfwise.guard import InvalidQueryError, RateLimiter, clean_query


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("  vegan   protein bar ", "vegan protein bar"),
        ("sugar-free 50% cocoa", "sugar-free 50% cocoa"),
        ("kids' snacks under £2", "kids' snacks under £2"),
        ("ｐｒｏｔｅｉｎ", "protein"),  # NFKC folds full-width letters
        ("thé vert", "thé vert"),
    ],
)
def test_clean_query_accepts(raw: str, expected: str) -> None:
    assert clean_query(raw) == expected


@pytest.mark.parametrize(
    "raw",
    ["", " a ", "x" * 201, "<script>alert(1)</script>", "{{7*7}}", "`rm -rf`", "!!!", "bar\x00"],
)
def test_clean_query_rejects(raw: str) -> None:
    with pytest.raises(InvalidQueryError):
        clean_query(raw)


def test_rate_limiter_window() -> None:
    limiter = RateLimiter(per_minute=2)
    assert limiter.allow("ip", now=0)[0]
    assert limiter.allow("ip", now=1)[0]
    allowed, retry = limiter.allow("ip", now=2)
    assert not allowed and retry == pytest.approx(58)
    assert limiter.allow("other", now=2)[0]  # keys are independent
    assert limiter.allow("ip", now=60.5)[0]  # first hit has left the window


def test_rate_limiter_sweeps_idle_keys() -> None:
    limiter = RateLimiter(per_minute=1)
    limiter._last_sweep = 0  # the test drives its own clock
    limiter.allow("a", now=0)
    limiter.allow("b", now=100)
    assert "a" not in limiter._hits
