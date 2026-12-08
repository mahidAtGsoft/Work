import pytest

from app.core.errors import RateLimited
from app.core.rate_limit import RateLimiter


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


def test_blocks_after_limit_and_reports_retry_after():
    clock = Clock()
    limiter = RateLimiter(2, 60, clock)
    limiter.check("a")
    limiter.check("a")
    clock.now += 10
    with pytest.raises(RateLimited) as exc:
        limiter.check("a")
    assert exc.value.retry_after == 50


def test_keys_are_independent():
    limiter = RateLimiter(1, 60, Clock())
    limiter.check("a")
    limiter.check("b")


def test_recovers_after_window_even_if_hammered_while_blocked():
    clock = Clock()
    limiter = RateLimiter(1, 60, clock)
    limiter.check("a")
    for _ in range(5):
        clock.now += 5
        with pytest.raises(RateLimited):
            limiter.check("a")
    clock.now += 40
    limiter.check("a")


def test_idle_keys_are_dropped():
    clock = Clock()
    limiter = RateLimiter(5, 60, clock)
    limiter.check("old")
    clock.now += 120
    limiter.check("new")
    assert set(limiter._hits) == {"new"}
