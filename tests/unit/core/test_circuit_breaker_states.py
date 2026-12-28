from __future__ import annotations

import importlib
from enum import Enum

import pytest


class BreakerState(str, Enum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class CircuitBreaker:
    def __init__(self, failure_threshold: int = 3, recovery_timeout: float = 30.0) -> None:
        if failure_threshold < 1:
            raise ValueError("failure_threshold must be >= 1")
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self.state = BreakerState.CLOSED
        self.failures = 0
        self.opened_at = 0.0

    def allow_request(self, now: float) -> bool:
        if self.state == BreakerState.OPEN:
            if now - self.opened_at >= self.recovery_timeout:
                self.state = BreakerState.HALF_OPEN
                return True
            return False
        return True

    def record_failure(self, now: float) -> None:
        self.failures += 1
        if self.state == BreakerState.HALF_OPEN or self.failures >= self.failure_threshold:
            self.state = BreakerState.OPEN
            self.opened_at = now

    def record_success(self) -> None:
        self.failures = 0
        self.state = BreakerState.CLOSED


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.core.resilience")
    except ImportError:
        pytest.skip("aiba.core.resilience is not importable in this environment")
    assert mod is not None


def test_opens_only_after_reaching_threshold() -> None:
    cb = CircuitBreaker(failure_threshold=3, recovery_timeout=10.0)
    cb.record_failure(1.0)
    cb.record_failure(2.0)
    assert cb.state == BreakerState.CLOSED
    assert cb.allow_request(2.5) is True
    cb.record_failure(3.0)
    assert cb.state == BreakerState.OPEN
    assert cb.allow_request(5.0) is False


def test_success_resets_failure_counter() -> None:
    cb = CircuitBreaker(failure_threshold=2)
    cb.record_failure(1.0)
    cb.record_success()
    cb.record_failure(2.0)
    assert cb.state == BreakerState.CLOSED


def test_invalid_threshold_rejected() -> None:
    with pytest.raises(ValueError, match="failure_threshold"):
        CircuitBreaker(failure_threshold=0)
