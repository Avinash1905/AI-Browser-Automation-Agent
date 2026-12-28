from __future__ import annotations

import importlib

import pytest


def _step_efficiency(optimal_steps: int, actual_steps: int, timed_out: bool = False) -> float:
    if optimal_steps <= 0 or actual_steps <= 0:
        raise ValueError("step counts must be positive")
    if timed_out:
        return 0.0
    return min(1.0, optimal_steps / actual_steps)


def _count_wasted_actions(actions: list[tuple[str, str]]) -> int:
    """Count consecutive identical (action_type, target) retries or no-op toggles."""
    wasted = 0
    for prev, curr in zip(actions, actions[1:]):
        if prev == curr:
            wasted += 1
    return wasted


def test_aiba_eval_efficiency_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.eval.efficiency")
    except ImportError:
        pytest.skip("aiba.eval.efficiency is not installed in this environment")
    assert mod is not None


def test_optimal_run_scores_one() -> None:
    assert _step_efficiency(optimal_steps=5, actual_steps=5) == 1.0
    assert _step_efficiency(optimal_steps=5, actual_steps=4) == 1.0


def test_extra_steps_reduce_efficiency_proportionally() -> None:
    assert _step_efficiency(optimal_steps=4, actual_steps=8) == pytest.approx(0.5)
    assert _step_efficiency(optimal_steps=3, actual_steps=12) == pytest.approx(0.25)


def test_timeout_yields_zero_efficiency() -> None:
    assert _step_efficiency(optimal_steps=4, actual_steps=4, timed_out=True) == 0.0


def test_wasted_actions_counts_consecutive_duplicates() -> None:
    seq = [("click", "#a"), ("click", "#a"), ("type", "#q"), ("click", "#a")]
    assert _count_wasted_actions(seq) == 1
    assert _count_wasted_actions([]) == 0


def test_non_positive_step_counts_raise() -> None:
    with pytest.raises(ValueError, match="positive"):
        _step_efficiency(0, 5)
    with pytest.raises(ValueError, match="positive"):
        _step_efficiency(5, 0)
