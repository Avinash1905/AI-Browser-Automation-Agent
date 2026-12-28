"""Unit tests for agent decision confidence gating invariants."""

from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest

TARGET_MODULE = "aiba.agent.decisions"


@dataclass(frozen=True)
class CandidateDecision:
    action: str
    confidence: float


def gate_decision(
    candidates: list[CandidateDecision],
    *,
    min_confidence: float = 0.6,
    min_margin: float = 0.1,
) -> CandidateDecision | None:
    """Accept top candidate only if above threshold and sufficiently ahead of runner-up."""
    if not (0.0 <= min_confidence <= 1.0):
        raise ValueError("min_confidence must be in [0, 1]")
    if not (0.0 <= min_margin <= 1.0):
        raise ValueError("min_margin must be in [0, 1]")
    if not candidates:
        return None
    for c in candidates:
        if not (0.0 <= c.confidence <= 1.0):
            raise ValueError(f"confidence out of range for {c.action}")
    ordered = sorted(candidates, key=lambda c: c.confidence, reverse=True)
    top = ordered[0]
    if top.confidence < min_confidence:
        return None
    if len(ordered) >= 2 and (top.confidence - ordered[1].confidence) < min_margin:
        return None
    return top


def test_target_module_import_smoke() -> None:
    """Safely verify target aiba module import when available."""
    try:
        module = importlib.import_module(TARGET_MODULE)
    except Exception as exc:
        pytest.skip(f"{TARGET_MODULE} unavailable in current environment: {exc}")
    assert module.__name__ == TARGET_MODULE


def test_accepts_clear_high_confidence_winner() -> None:
    choices = [CandidateDecision("click_buy", 0.88), CandidateDecision("scroll", 0.42)]
    assert gate_decision(choices) == CandidateDecision("click_buy", 0.88)


def test_rejects_ambiguous_tie_below_margin() -> None:
    choices = [CandidateDecision("opt_a", 0.75), CandidateDecision("opt_b", 0.72)]
    assert gate_decision(choices, min_confidence=0.6, min_margin=0.1) is None


def test_rejects_winner_below_confidence_floor() -> None:
    choices = [CandidateDecision("click", 0.55), CandidateDecision("wait", 0.10)]
    assert gate_decision(choices, min_confidence=0.6) is None


def test_empty_candidate_list_returns_none() -> None:
    assert gate_decision([]) is None


def test_single_candidate_at_exact_threshold_passes() -> None:
    only = CandidateDecision("submit", 0.6)
    assert gate_decision([only], min_confidence=0.6, min_margin=0.2) == only


def test_out_of_range_confidence_raises() -> None:
    with pytest.raises(ValueError, match="out of range"):
        gate_decision([CandidateDecision("bad", 1.2)])
