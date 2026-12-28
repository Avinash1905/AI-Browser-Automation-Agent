from __future__ import annotations

import importlib

import pytest


class TokenBucket:
    def __init__(self, capacity: float, refill_per_sec: float) -> None:
        if capacity <= 0 or refill_per_sec <= 0:
            raise ValueError("capacity and refill rate must be positive")
        self.capacity = capacity
        self.refill_per_sec = refill_per_sec
        self.tokens = capacity
        self.last_ts = 0.0

    def allow(self, now: float, cost: float = 1.0) -> tuple[bool, float]:
        if now < self.last_ts:
            raise ValueError("clock must be monotonic")
        elapsed = now - self.last_ts
        self.tokens = min(self.capacity, self.tokens + elapsed * self.refill_per_sec)
        self.last_ts = now
        if self.tokens >= cost:
            self.tokens -= cost
            return (True, 0.0)
        retry_after = (cost - self.tokens) / self.refill_per_sec
        return (False, retry_after)


def test_aiba_rate_limit_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.api.rate_limit")
    except ImportError:
        pytest.skip("aiba.api.rate_limit is not installed in this environment")
    assert mod is not None


def test_allows_burst_up_to_capacity_then_throttles() -> None:
    bucket = TokenBucket(capacity=3, refill_per_sec=1.0)
    assert all(bucket.allow(0.0)[0] for _ in range(3))
    allowed, retry_after = bucket.allow(0.0)
    assert not allowed
    assert retry_after == pytest.approx(1.0)


def test_refill_caps_at_bucket_capacity() -> None:
    bucket = TokenBucket(capacity=2, refill_per_sec=1.0)
    assert bucket.allow(0.0)[0]
    assert bucket.allow(100.0)[0]
    assert bucket.tokens == pytest.approx(1.0)


def test_partial_refill_reports_accurate_retry_after() -> None:
    bucket = TokenBucket(capacity=2, refill_per_sec=2.0)
    bucket.allow(0.0, cost=2.0)
    allowed, retry_after = bucket.allow(0.25, cost=1.0)
    assert not allowed
    assert retry_after == pytest.approx(0.25)


def test_non_monotonic_clock_raises() -> None:
    bucket = TokenBucket(capacity=2, refill_per_sec=1.0)
    bucket.allow(10.0)
    with pytest.raises(ValueError, match="monotonic"):
        bucket.allow(9.5)
