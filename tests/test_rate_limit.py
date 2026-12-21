"""Unit tests for sliding-window rate limiting."""

from concurrent.futures import ThreadPoolExecutor

import pytest
from pydantic import ValidationError

from app.core.config import RateLimitSettings
from app.core.rate_limit import (
    RateLimitResult,
    SlidingWindowRateLimiter,
)


class FakeClock:
    """Control elapsed time without sleeping during tests."""

    def __init__(self):
        self.current = 0.0

    def __call__(self):
        return self.current

    def advance(self, seconds):
        self.current += seconds


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def limiter(clock):
    return SlidingWindowRateLimiter(
        window_seconds=60,
        max_keys=100,
        clock=clock,
    )


def test_first_request_allowed(limiter):
    result = limiter.check("user-1", 3)

    assert isinstance(result, RateLimitResult)
    assert result.allowed is True
    assert result.remaining == 2
    assert result.retry_after == 0


def test_exact_limit_allowed(limiter):
    for _ in range(3):
        assert limiter.check("user-1", 3).allowed


def test_excess_request_rejected(limiter):
    for _ in range(3):
        limiter.check("user-1", 3)

    result = limiter.check("user-1", 3)

    assert result.allowed is False
    assert result.remaining == 0
    assert result.retry_after == 60


def test_remaining_request_count(limiter):
    assert limiter.check("user", 3).remaining == 2
    assert limiter.check("user", 3).remaining == 1
    assert limiter.check("user", 3).remaining == 0


def test_independent_users(limiter):
    assert limiter.check("user-a", 1).allowed
    assert not limiter.check("user-a", 1).allowed
    assert limiter.check("user-b", 1).allowed


def test_independent_endpoint_quotas(limiter):
    assert limiter.check("chat:user", 1).allowed
    assert not limiter.check("chat:user", 1).allowed
    assert limiter.check("search:user", 1).allowed
    assert limiter.check("upload:user", 1).allowed


def test_window_expiration(limiter, clock):
    limiter.check("user", 1)

    clock.advance(60)

    assert limiter.check("user", 1).allowed


def test_request_before_expiration(limiter, clock):
    limiter.check("user", 1)

    clock.advance(59)

    result = limiter.check("user", 1)

    assert result.allowed is False
    assert result.retry_after == 1


def test_fractional_retry_time(limiter, clock):
    limiter.check("user", 1)

    clock.advance(58.2)

    result = limiter.check("user", 1)

    assert result.retry_after == 2


def test_rejected_request_does_not_extend_window(
    limiter,
    clock,
):
    limiter.check("user", 1)

    clock.advance(30)

    assert not limiter.check("user", 1).allowed

    clock.advance(30)

    assert limiter.check("user", 1).allowed


def test_sliding_window(limiter, clock):
    limiter.check("user", 3)

    clock.advance(10)
    limiter.check("user", 3)

    clock.advance(10)
    limiter.check("user", 3)

    clock.advance(10)

    result = limiter.check("user", 3)

    assert result.allowed is False
    assert result.retry_after == 30

    clock.advance(30)

    assert limiter.check("user", 3).allowed

    assert not limiter.check("user", 3).allowed


def test_partial_window_expiration(limiter, clock):
    limiter.check("user", 3)

    clock.advance(20)
    limiter.check("user", 3)

    clock.advance(20)
    limiter.check("user", 3)

    clock.advance(20)

    result = limiter.check("user", 3)

    assert result.allowed is True
    assert result.remaining == 0


def test_automatic_cleanup(limiter, clock):
    limiter.check("user-a", 3)
    limiter.check("user-b", 3)

    assert limiter.active_keys == 2

    clock.advance(61)

    assert limiter.active_keys == 0


def test_cleanup_preserves_active_users(limiter, clock):
    limiter.check("user-a", 3)

    clock.advance(30)

    limiter.check("user-b", 3)

    clock.advance(31)

    assert limiter.active_keys == 1


def test_clear_limiter(limiter):
    limiter.check("user", 1)

    assert not limiter.check("user", 1).allowed

    limiter.clear()

    assert limiter.active_keys == 0
    assert limiter.check("user", 1).allowed


def test_maximum_key_capacity(clock):
    limiter = SlidingWindowRateLimiter(
        window_seconds=60,
        max_keys=2,
        clock=clock,
    )

    assert limiter.check("a", 1).allowed
    assert limiter.check("b", 1).allowed

    result = limiter.check("c", 1)

    assert result.allowed is False
    assert result.retry_after == 60
    assert limiter.active_keys == 2


def test_capacity_preserves_existing_quotas(clock):
    limiter = SlidingWindowRateLimiter(
        window_seconds=60,
        max_keys=1,
        clock=clock,
    )

    assert limiter.check("a", 1).allowed
    assert not limiter.check("b", 1).allowed
    assert not limiter.check("a", 1).allowed


def test_capacity_recovered_after_expiration(clock):
    limiter = SlidingWindowRateLimiter(
        window_seconds=60,
        max_keys=1,
        clock=clock,
    )

    assert limiter.check("a", 1).allowed

    clock.advance(60)

    assert limiter.check("b", 1).allowed
    assert limiter.active_keys == 1


def test_concurrent_requests(limiter):
    def submit_request(_):
        return limiter.check("shared-user", 10).allowed

    with ThreadPoolExecutor(max_workers=20) as executor:
        results = list(
            executor.map(
                submit_request,
                range(100),
            )
        )

    assert results.count(True) == 10
    assert results.count(False) == 90


@pytest.mark.parametrize("key", ["", "   "])
def test_invalid_key(limiter, key):
    with pytest.raises(ValueError):
        limiter.check(key, 5)


@pytest.mark.parametrize("limit", [0, -1])
def test_invalid_request_limit(limiter, limit):
    with pytest.raises(ValueError):
        limiter.check("user", limit)


@pytest.mark.parametrize("window", [0, -1])
def test_invalid_window(window):
    with pytest.raises(ValueError):
        SlidingWindowRateLimiter(
            window_seconds=window
        )


@pytest.mark.parametrize("maximum", [0, -1])
def test_invalid_maximum_keys(maximum):
    with pytest.raises(ValueError):
        SlidingWindowRateLimiter(
            max_keys=maximum
        )


def test_custom_rate_limit_settings():
    settings = RateLimitSettings(
        rate_limit_window_seconds=120,
        rate_limit_chat=25,
        rate_limit_login=8,
    )

    assert settings.rate_limit_window_seconds == 120
    assert settings.rate_limit_chat == 25
    assert settings.rate_limit_login == 8


@pytest.mark.parametrize(
    "overrides",
    [
        {"rate_limit_window_seconds": 0},
        {"rate_limit_window_seconds": 3601},
        {"rate_limit_register": 0},
        {"rate_limit_login": -1},
        {"rate_limit_upload": 0},
        {"rate_limit_search": 0},
        {"rate_limit_chat": 0},
        {"rate_limit_chat": 1001},
        {"rate_limit_max_keys": 0},
        {"rate_limit_max_keys": 100001},
    ],
)
def test_invalid_settings(overrides):
    with pytest.raises(ValidationError):
        RateLimitSettings(**overrides)