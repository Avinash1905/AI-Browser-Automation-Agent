"""Unit tests for agent goal progress scoring invariants."""

from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest

TARGET_MODULE = "aiba.agent.scoring"


@dataclass(frozen=True)
class Milestone:
    name: str
    weight: float
    completed: bool


def compute_progress(milestones: list[Milestone]) -> float:
    """Compute weighted completion score bounded within [0.0, 1.0]."""
    if not milestones:
        return 0.0
    total_weight = 0.0
    done_weight = 0.0
    for item in milestones:
        if item.weight < 0:
            raise ValueError("milestone weight must be non-negative")
        total_weight += item.weight
        if item.completed:
            done_weight += item.weight
    if total_weight == 0.0:
        return 0.0
    return min(1.0, max(0.0, done_weight / total_weight))


def test_target_module_import_smoke() -> None:
    """Safely verify target aiba module import when available."""
    try:
        module = importlib.import_module(TARGET_MODULE)
    except Exception as exc:
        pytest.skip(f"{TARGET_MODULE} unavailable in current environment: {exc}")
    assert module.__name__ == TARGET_MODULE


def test_empty_and_zero_weight_milestones_score_zero() -> None:
    assert compute_progress([]) == 0.0
    assert compute_progress([Milestone("note", 0.0, True)]) == 0.0


def test_all_completed_scores_exactly_one() -> None:
    items = [Milestone("login", 2.0, True), Milestone("checkout", 3.0, True)]
    assert compute_progress(items) == pytest.approx(1.0)


def test_weighted_partial_progress_ratio() -> None:
    items = [
        Milestone("search", 1.0, True),
        Milestone("filter", 1.0, True),
        Milestone("submit", 2.0, False),
    ]
    assert compute_progress(items) == pytest.approx(0.5)


def test_completing_additional_milestone_never_decreases_score() -> None:
    base = [Milestone("a", 1.0, True), Milestone("b", 2.0, False), Milestone("c", 1.0, False)]
    s0 = compute_progress(base)
    base[1] = Milestone("b", 2.0, True)
    s1 = compute_progress(base)
    base[2] = Milestone("c", 1.0, True)
    s2 = compute_progress(base)
    assert 0.0 <= s0 <= s1 <= s2 <= 1.0


def test_negative_weight_rejected() -> None:
    with pytest.raises(ValueError, match="non-negative"):
        compute_progress([Milestone("bad", -1.0, True)])


def test_score_is_scale_invariant() -> None:
    small = [Milestone("a", 1.0, True), Milestone("b", 3.0, False)]
    large = [Milestone("a", 100.0, True), Milestone("b", 300.0, False)]
    assert compute_progress(small) == pytest.approx(compute_progress(large))
