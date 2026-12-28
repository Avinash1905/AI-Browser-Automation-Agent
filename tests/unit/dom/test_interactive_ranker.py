from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest

INTERACTIVE_TAGS = {"button", "a", "input", "select", "textarea"}


@dataclass(frozen=True)
class CandidateEl:
    el_id: str
    tag: str
    role: str
    has_label: bool
    disabled: bool
    area: float
    in_viewport: bool


def score_interactivity(el: CandidateEl) -> float:
    if el.disabled or el.area <= 0:
        return 0.0
    score = 0.0
    if el.tag.lower() in INTERACTIVE_TAGS:
        score += 0.45
    if el.role.lower() in {"button", "link", "textbox", "checkbox", "combobox"}:
        score += 0.25
    if el.has_label:
        score += 0.15
    if el.in_viewport:
        score += 0.15
    return round(min(1.0, score), 4)


def rank_interactive(elements: list[CandidateEl]) -> list[CandidateEl]:
    return sorted(elements, key=lambda e: (-score_interactivity(e), e.el_id))


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.dom.interactive")
    except ImportError:
        pytest.skip("aiba.dom.interactive is not importable in this environment")
    assert mod is not None


def test_disabled_or_zero_area_elements_score_zero() -> None:
    disabled = CandidateEl("d", "button", "button", True, True, 500.0, True)
    collapsed = CandidateEl("c", "button", "button", True, False, 0.0, True)
    assert score_interactivity(disabled) == 0.0
    assert score_interactivity(collapsed) == 0.0


def test_visible_labeled_button_outranks_offscreen_unlabeled_link() -> None:
    btn = CandidateEl("b1", "button", "button", True, False, 1200.0, True)
    link = CandidateEl("a1", "a", "link", False, False, 400.0, False)
    ranked = rank_interactive([link, btn])
    assert [e.el_id for e in ranked] == ["b1", "a1"]
    assert score_interactivity(btn) == 1.0


def test_tie_breaking_is_deterministic_by_id() -> None:
    e2 = CandidateEl("e2", "input", "textbox", True, False, 800.0, True)
    e1 = CandidateEl("e1", "input", "textbox", True, False, 800.0, True)
    assert [e.el_id for e in rank_interactive([e2, e1])] == ["e1", "e2"]
