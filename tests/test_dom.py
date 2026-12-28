"""Tests for DOM parsing, accessibility attributes, and self-healing locators."""

from __future__ import annotations

import importlib
import importlib.util

from aiba.api.routes_workflows import extract_html_structured
from aiba.eval.benchmark import BenchmarkCase, evaluate_case
from aiba.eval.metrics import LocatorEvent, locator_healing_rate


def test_dom_table_and_navigation_extraction(sample_html: str) -> None:
    parsed = extract_html_structured(sample_html, mode="auto")
    assert parsed["headings"] == [{"level": 1, "text": "Catalog"}]
    assert len(parsed["links"]) == 2
    assert parsed["tables"][0]["headers"] == ["Item", "Price"]
    assert len(parsed["tables"][0]["rows"]) == 2


def test_self_healing_recovers_renamed_id_via_aria_label() -> None:
    case = BenchmarkCase(
        case_id="heal_btn",
        category="self_healing",
        html='<button id="btn-v3" aria-label="Save changes" data-testid="save-action">Save</button>',
        target_selector="#legacy-save",
        fallback_tokens=("save", "changes"),
        optimal_steps=2,
    )
    record = evaluate_case(case)
    assert record.succeeded is True
    assert record.locator_events[0].matched_directly is False
    assert record.locator_events[0].healed is True
    assert record.locator_events[0].confidence == 1.0


def test_self_healing_failure_when_no_fallback_matches() -> None:
    case = BenchmarkCase(
        case_id="heal_miss",
        category="self_healing",
        html="<div><span>Unrelated text</span></div>",
        target_selector="#missing-btn",
        fallback_tokens=("checkout",),
        max_steps=5,
    )
    record = evaluate_case(case)
    assert record.succeeded is False
    assert record.steps_taken == 5
    assert record.error is not None


def test_locator_healing_rate_metric() -> None:
    events = [
        LocatorEvent("#a", matched_directly=True),
        LocatorEvent("#b", matched_directly=False, healed=True),
        LocatorEvent("#c", matched_directly=False, healed=False),
    ]
    assert locator_healing_rate(events) == 0.5


def test_dom_package_importable_when_present() -> None:
    spec = importlib.util.find_spec("aiba.dom")
    if spec is None:
        return
    module = importlib.import_module("aiba.dom")
    assert module is not None
