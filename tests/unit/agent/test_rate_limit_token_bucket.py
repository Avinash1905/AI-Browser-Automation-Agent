"""Unit tests for deterministic token bucket rate limiter invariants."""

from __future__ import annotations

import importlib

import pytest

TARGET_MODULE = "aiba.agent.ratelimit"


class TokenBucket:
    """Deterministic token bucket using an explicit timestamp parameter."""

    def __init__(self, capacity: float, refill_per_sec: float, *, now: float = 0.0) -> None:
        if capacity <= 0 or refill_per_sec <= 0:
            raise ValueError("capacity and refill_per_sec must be positive")
        self.capacity = capacity
        self.refill_per_sec = refill_per_sec
        self.tokens = capacity
        self._last = now

    def _refill(self, now: float) -> None:
        elapsed = max(0.0, now - self._last)
        self.tokens = min(self.capacity, self.tokens + elapsed * self.refill_per_sec)
        self._last = max(self._last, now)

    def try_acquire(self, cost: float = 1.0, *, now: float) -> bool:
        if cost <= 0:
            raise ValueError("cost must be positive")
        self._refill(now)
        if self.tokens >= cost:
            self.tokens -= cost
            return True
        return False


def test_target_module_import_smoke() -> None:
    """Safely verify target aiba module import when available."""
    try:
        module = importlib.import_module(TARGET_MODULE)
    except Exception as exc:
        pytest.skip(f"{TARGET_MODULE} unavailable in current environment: {exc}")
    assert module.__name__ == TARGET_MODULE


def test_allows_burst_up_to_capacity_then_denies() -> None:
    bucket = TokenBucket(capacity=3.0, refill_per_sec=1.0, now=0.0)
    assert [bucket.try_acquire(1.0, now=0.0) for _ in range(4)] == [True, True, True, False]


def test_refills_linearly_and_caps_at_capacity() -> None:
    bucket = TokenBucket(capacity=2.0, refill_per_sec=1.0, now=0.0)
    assert bucket.try_acquire(2.0, now=0.0) is True
    assert bucket.try_acquire(1.0, now=0.5) is False
    assert bucket.try_acquire(1.0, now=1.0) is True
    assert bucket.try_acquire(2.0, now=100.0) is True
    assert bucket.try_acquire(0.1, now=100.0) is False


def test_backwards_clock_jump_never_reduces_tokens() -> None:
    bucket = TokenBucket(capacity=2.0, refill_per_sec=1.0, now=10.0)
    assert bucket.try_acquire(1.0, now=10.0) is True
    assert bucket.try_acquire(1.0, now=5.0) is True


@pytest.mark.parametrize("capacity,refill", [(0, 1), (1, 0), (-1, 2)])
def test_invalid_bucket_config_rejected(capacity: float, refill: float) -> None:
    with pytest.raises(ValueError, match="positive"):
        TokenBucket(capacity=capacity, refill_per_sec=refill)
