from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest


@dataclass(frozen=True)
class Candidate:
    locator: str
    score: float


def choose_healed_locator(
    primary: str,
    primary_found: bool,
    candidates: list[Candidate],
    *,
    min_score: float = 0.65,
    min_margin: float = 0.10,
) -> tuple[str | None, str]:
    if primary_found:
        return primary, "primary"
    eligible = sorted([c for c in candidates if c.score >= min_score], key=lambda c: c.score, reverse=True)
    if not eligible:
        return None, "no_match"
    if len(eligible) >= 2 and (eligible[0].score - eligible[1].score) < min_margin:
        return None, "ambiguous"
    return eligible[0].locator, "healed"


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.dom.self_healing")
    except ImportError:
        pytest.skip("aiba.dom.self_healing is not importable in this environment")
    assert mod is not None


def test_primary_hit_bypasses_healing() -> None:
    loc, reason = choose_healed_locator("#submit", True, [Candidate("#alt", 0.99)])
    assert (loc, reason) == ("#submit", "primary")


def test_selects_clear_best_candidate_above_threshold() -> None:
    cands = [Candidate(".btn-cancel", 0.50), Candidate(".btn-save", 0.91), Candidate(".btn-apply", 0.72)]
    loc, reason = choose_healed_locator("#save", False, cands)
    assert (loc, reason) == (".btn-save", "healed")


def test_rejects_ambiguous_close_candidates() -> None:
    cands = [Candidate(".btn-1", 0.85), Candidate(".btn-2", 0.80)]
    loc, reason = choose_healed_locator("#save", False, cands, min_margin=0.10)
    assert (loc, reason) == (None, "ambiguous")


def test_rejects_candidates_below_min_score() -> None:
    cands = [Candidate(".weak", 0.64)]
    loc, reason = choose_healed_locator("#save", False, cands, min_score=0.65)
    assert (loc, reason) == (None, "no_match")


def test_empty_candidate_list_returns_no_match() -> None:
    assert choose_healed_locator("#missing", False, []) == (None, "no_match")
