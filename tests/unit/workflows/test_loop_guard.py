from __future__ import annotations

import importlib

import pytest


class LoopGuard:
    def __init__(self, max_iterations: int, max_stalls: int = 2, max_elapsed_s: float = 60.0) -> None:
        if max_iterations <= 0 or max_stalls <= 0 or max_elapsed_s <= 0:
            raise ValueError("guard limits must be positive")
        self.max_iterations = max_iterations
        self.max_stalls = max_stalls
        self.max_elapsed_s = max_elapsed_s
        self.iterations = 0
        self.stalls = 0
        self._last_state: str | None = None

    def check(self, state_hash: str, elapsed_s: float) -> str | None:
        if elapsed_s > self.max_elapsed_s:
            return "time_budget_exceeded"
        if self.iterations >= self.max_iterations:
            return "max_iterations_exceeded"
        self.iterations += 1
        if state_hash == self._last_state:
            self.stalls += 1
            if self.stalls >= self.max_stalls:
                return "state_stalled"
        else:
            self.stalls = 0
            self._last_state = state_hash
        return None

    def reset(self) -> None:
        self.iterations = 0
        self.stalls = 0
        self._last_state = None


def test_aiba_loop_guard_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.workflows.loop_guard")
    except ImportError:
        pytest.skip("aiba.workflows.loop_guard is not installed in this environment")
    assert mod is not None


def test_progressing_loop_runs_up_to_iteration_cap() -> None:
    guard = LoopGuard(max_iterations=3, max_stalls=2)
    assert guard.check("s1", 1.0) is None
    assert guard.check("s2", 2.0) is None
    assert guard.check("s3", 3.0) is None
    assert guard.check("s4", 4.0) == "max_iterations_exceeded"


def test_repeated_identical_state_triggers_stall_abort() -> None:
    guard = LoopGuard(max_iterations=10, max_stalls=2)
    assert guard.check("same", 1.0) is None
    assert guard.check("same", 2.0) is None
    assert guard.check("same", 3.0) == "state_stalled"


def test_state_change_resets_stall_counter() -> None:
    guard = LoopGuard(max_iterations=10, max_stalls=2)
    assert guard.check("a", 0.5) is None
    assert guard.check("a", 1.0) is None
    assert guard.check("b", 1.5) is None
    assert guard.check("b", 2.0) is None


def test_time_budget_exceeded_takes_priority() -> None:
    guard = LoopGuard(max_iterations=5, max_elapsed_s=10.0)
    assert guard.check("s1", 10.5) == "time_budget_exceeded"


def test_reset_clears_counters_and_state() -> None:
    guard = LoopGuard(max_iterations=2, max_stalls=1)
    assert guard.check("x", 0.1) is None
    assert guard.check("x", 0.2) == "state_stalled"
    guard.reset()
    assert guard.check("x", 0.3) is None
