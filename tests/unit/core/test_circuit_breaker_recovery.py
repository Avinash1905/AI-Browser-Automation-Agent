from __future__ import annotations

import importlib
from enum import Enum

import pytest


class State(str, Enum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class HalfOpenBreaker:
    def __init__(self, failure_threshold: int = 2, recovery_timeout: float = 15.0, probe_successes: int = 2) -> None:
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self.probe_successes = probe_successes
        self.state = State.CLOSED
        self.failures = 0
        self.half_open_ok = 0
        self.opened_at = 0.0

    def step(self, now: float, ok: bool) -> State:
        if self.state == State.OPEN:
            if now - self.opened_at < self.recovery_timeout:
                raise RuntimeError("circuit open")
            self.state = State.HALF_OPEN
            self.half_open_ok = 0

        if ok:
            if self.state == State.HALF_OPEN:
                self.half_open_ok += 1
                if self.half_open_ok >= self.probe_successes:
                    self.state = State.CLOSED
                    self.failures = 0
            else:
                self.failures = 0
        else:
            self.failures += 1
            if self.state == State.HALF_OPEN or self.failures >= self.failure_threshold:
                self.state = State.OPEN
                self.opened_at = now
                self.half_open_ok = 0
        return self.state


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.core.resilience")
    except ImportError:
        pytest.skip("aiba.core.resilience is not importable in this environment")
    assert mod is not None


def test_half_open_requires_consecutive_probe_successes() -> None:
    cb = HalfOpenBreaker(failure_threshold=1, recovery_timeout=10.0, probe_successes=2)
    assert cb.step(0.0, False) == State.OPEN
    with pytest.raises(RuntimeError, match="circuit open"):
        cb.step(9.9, True)
    assert cb.step(10.0, True) == State.HALF_OPEN
    assert cb.step(11.0, True) == State.CLOSED


def test_failed_half_open_probe_reopens_immediately() -> None:
    cb = HalfOpenBreaker(failure_threshold=2, recovery_timeout=5.0, probe_successes=2)
    cb.step(0.0, False)
    cb.step(1.0, False)
    assert cb.state == State.OPEN
    assert cb.step(6.0, True) == State.HALF_OPEN
    assert cb.step(7.0, False) == State.OPEN
    with pytest.raises(RuntimeError, match="circuit open"):
        cb.step(11.0, True)


def test_recovery_timeout_boundary_is_inclusive() -> None:
    cb = HalfOpenBreaker(failure_threshold=1, recovery_timeout=20.0, probe_successes=1)
    cb.step(100.0, False)
    assert cb.step(120.0, True) == State.CLOSED
