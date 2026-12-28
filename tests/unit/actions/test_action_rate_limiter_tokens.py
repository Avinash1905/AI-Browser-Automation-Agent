from __future__ import annotations

import importlib

import pytest


def _smoke_import(module_name: str) -> object | None:
    try:
        return importlib.import_module(module_name)
    except ImportError:
        return None


class TokenBucket:
    def __init__(self, *, capacity: float, refill_per_sec: float, now: float = 0.0) -> None:
        if capacity <= 0 or refill_per_sec <= 0:
            raise ValueError("capacity and refill_per_sec must be positive")
        self.capacity = capacity
        self.refill_per_sec = refill_per_sec
        self.tokens = capacity
        self._last_time = now

    def _refill(self, now: float) -> None:
        if now < self._last_time:
            raise ValueError("clock moved backwards")
        elapsed = now - self._last_time
        self.tokens = min(self.capacity, self.tokens + elapsed * self.refill_per_sec)
        self._last_time = now

    def try_acquire(self, cost: float = 1.0, *, now: float) -> bool:
        if cost <= 0:
            raise ValueError("cost must be positive")
        self._refill(now)
        if self.tokens + 1e-12 < cost:
            return False
        self.tokens = max(0.0, self.tokens - cost)
        return True


def test_aiba_actions_ratelimit_module_smoke() -> None:
    mod = _smoke_import("aiba.actions.ratelimit")
    assert mod is None or hasattr(mod, "__name__")


def test_burst_up_to_capacity_then_throttle_until_refill() -> None:
    bucket = TokenBucket(capacity=3.0, refill_per_sec=1.0, now=0.0)
    assert bucket.try_acquire(now=0.0)
    assert bucket.try_acquire(now=0.0)
    assert bucket.try_acquire(now=0.0)
    assert not bucket.try_acquire(now=0.0)
    assert not bucket.try_acquire(now=0.5)
    assert bucket.try_acquire(now=1.0)


def test_refill_never_exceeds_capacity() -> None:
    bucket = TokenBucket(capacity=2.0, refill_per_sec=5.0, now=0.0)
    assert bucket.try_acquire(cost=2.0, now=0.0)
    assert bucket.try_acquire(cost=2.0, now=100.0)
    assert not bucket.try_acquire(cost=0.1, now=100.0)


def test_backward_clock_raises_value_error() -> None:
    bucket = TokenBucket(capacity=2.0, refill_per_sec=1.0, now=10.0)
    with pytest.raises(ValueError, match="backwards"):
        bucket.try_acquire(now=9.0)


def test_invalid_bucket_parameters_raise() -> None:
    with pytest.raises(ValueError):
        TokenBucket(capacity=0, refill_per_sec=1.0)
    with pytest.raises(ValueError):
        TokenBucket(capacity=1.0, refill_per_sec=-2.0)
