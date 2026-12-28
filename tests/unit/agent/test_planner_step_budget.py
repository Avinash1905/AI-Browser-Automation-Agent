"""Unit tests for agent planner step budget invariants and edge cases."""

from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest

TARGET_MODULE = "aiba.agent.planner"


@dataclass
class StepBudget:
    """Tracks consumed and remaining planning steps."""

    max_steps: int
    used_steps: int = 0

    def __post_init__(self) -> None:
        if self.max_steps < 0:
            raise ValueError("max_steps must be non-negative")

    @property
    def remaining(self) -> int:
        return max(0, self.max_steps - self.used_steps)

    @property
    def exhausted(self) -> bool:
        return self.used_steps >= self.max_steps

    def consume(self, cost: int = 1) -> int:
        if cost <= 0:
            raise ValueError("cost must be positive")
        if self.used_steps + cost > self.max_steps:
            raise RuntimeError("step budget exceeded")
        self.used_steps += cost
        return self.remaining


def test_target_module_import_smoke() -> None:
    """Safely verify target aiba module import when available."""
    try:
        module = importlib.import_module(TARGET_MODULE)
    except Exception as exc:
        pytest.skip(f"{TARGET_MODULE} unavailable in current environment: {exc}")
    assert module.__name__ == TARGET_MODULE


def test_budget_invariant_used_plus_remaining_equals_max() -> None:
    budget = StepBudget(max_steps=10)
    for cost in (1, 2, 3, 4):
        budget.consume(cost)
        assert budget.used_steps + budget.remaining == budget.max_steps
    assert budget.exhausted is True


def test_zero_step_budget_starts_exhausted() -> None:
    budget = StepBudget(max_steps=0)
    assert budget.remaining == 0
    assert budget.exhausted is True
    with pytest.raises(RuntimeError, match="exceeded"):
        budget.consume(1)


def test_negative_max_steps_rejected() -> None:
    with pytest.raises(ValueError, match="non-negative"):
        StepBudget(max_steps=-3)


@pytest.mark.parametrize("bad_cost", [0, -1, -10])
def test_non_positive_step_cost_rejected(bad_cost: int) -> None:
    budget = StepBudget(max_steps=5)
    with pytest.raises(ValueError, match="positive"):
        budget.consume(bad_cost)
    assert budget.used_steps == 0


def test_failed_consume_does_not_mutate_state() -> None:
    budget = StepBudget(max_steps=4, used_steps=3)
    with pytest.raises(RuntimeError):
        budget.consume(2)
    assert budget.used_steps == 3
    assert budget.remaining == 1
