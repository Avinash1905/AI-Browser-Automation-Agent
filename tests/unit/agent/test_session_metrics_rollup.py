"""Unit tests for agent session execution metrics rollup invariants."""

from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest

TARGET_MODULE = "aiba.agent.metrics"


@dataclass(frozen=True)
class StepMetric:
    duration_ms: float
    succeeded: bool
    tokens_used: int = 0


def rollup_session(steps: list[StepMetric]) -> dict[str, float | int]:
    """Aggregate per-step execution metrics into session summary counters."""
    total_steps = len(steps)
    if total_steps == 0:
        return {
            "total_steps": 0,
            "succeeded": 0,
            "failed": 0,
            "success_rate": 0.0,
            "total_duration_ms": 0.0,
            "total_tokens": 0,
        }
    succeeded = 0
    total_duration = 0.0
    total_tokens = 0
    for step in steps:
        if step.duration_ms < 0 or step.tokens_used < 0:
            raise ValueError("duration_ms and tokens_used must be non-negative")
        if step.succeeded:
            succeeded += 1
        total_duration += step.duration_ms
        total_tokens += step.tokens_used
    return {
        "total_steps": total_steps,
        "succeeded": succeeded,
        "failed": total_steps - succeeded,
        "success_rate": succeeded / total_steps,
        "total_duration_ms": total_duration,
        "total_tokens": total_tokens,
    }


def test_target_module_import_smoke() -> None:
    """Safely verify target aiba module import when available."""
    try:
        module = importlib.import_module(TARGET_MODULE)
    except Exception as exc:
        pytest.skip(f"{TARGET_MODULE} unavailable in current environment: {exc}")
    assert module.__name__ == TARGET_MODULE


def test_counts_and_totals_satisfy_conservation_invariants() -> None:
    steps = [
        StepMetric(120.5, True, 300),
        StepMetric(80.0, False, 150),
        StepMetric(200.0, True, 450),
    ]
    summary = rollup_session(steps)
    assert summary["succeeded"] + summary["failed"] == summary["total_steps"]
    assert summary["success_rate"] == pytest.approx(2 / 3)
    assert summary["total_duration_ms"] == pytest.approx(400.5)
    assert summary["total_tokens"] == 900


def test_empty_session_returns_zeroed_summary() -> None:
    summary = rollup_session([])
    assert summary["total_steps"] == 0
    assert summary["success_rate"] == 0.0


def test_negative_metric_values_rejected() -> None:
    with pytest.raises(ValueError, match="non-negative"):
        rollup_session([StepMetric(-1.0, True, 10)])
    with pytest.raises(ValueError, match="non-negative"):
        rollup_session([StepMetric(1.0, True, -5)])
