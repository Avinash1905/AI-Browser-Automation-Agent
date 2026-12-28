"""Offline synthetic web-task benchmark harness for ``aiba``."""

from __future__ import annotations

import re
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from aiba.api.routes_workflows import extract_html_structured
from aiba.eval.metrics import (
    EvalSummary,
    LocatorEvent,
    TaskMetricRecord,
    aggregate_metrics,
    extraction_f1,
)

_ID_ATTR_RE = re.compile(r'id=["\']([^"\']+)["\']')
_ARIA_ATTR_RE = re.compile(r'aria-label=["\']([^"\']+)["\']')
_DATA_TESTID_RE = re.compile(r'data-testid=["\']([^"\']+)["\']')


@dataclass(frozen=True, slots=True)
class BenchmarkCase:
    """Single deterministic synthetic web automation task."""

    case_id: str
    category: str
    html: str
    target_selector: str
    fallback_tokens: tuple[str, ...] = ()
    expected_items: tuple[str, ...] = ()
    optimal_steps: int = 2
    max_steps: int = 6
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class BenchmarkReport:
    """Full benchmark output including summary metrics and per-task records."""

    suite_name: str
    summary: EvalSummary
    records: list[TaskMetricRecord]

    def to_dict(self) -> dict[str, Any]:
        return {
            "suite_name": self.suite_name,
            "summary": self.summary.to_dict(),
            "tasks": [
                {
                    "task_id": r.task_id,
                    "category": r.category,
                    "succeeded": r.succeeded,
                    "steps_taken": r.steps_taken,
                    "optimal_steps": r.optimal_steps,
                    "duration_ms": round(r.duration_ms, 3),
                    "extraction_score": r.extraction_score,
                    "error": r.error,
                }
                for r in self.records
            ],
        }

    def format_summary(self) -> str:
        return f"=== Benchmark: {self.suite_name} ===\n{self.summary.format_summary()}"


def _resolve_selector_or_heal(case: BenchmarkCase) -> tuple[LocatorEvent, int]:
    """Check direct selector match, then fall back to token-based healing."""
    started = time.perf_counter()
    html = case.html
    direct = False
    if case.target_selector.startswith("#"):
        direct = case.target_selector[1:] in _ID_ATTR_RE.findall(html)
    elif case.target_selector in html:
        direct = True

    if direct:
        elapsed = (time.perf_counter() - started) * 1000.0
        return (
            LocatorEvent(
                selector=case.target_selector,
                matched_directly=True,
                healed=False,
                confidence=1.0,
                duration_ms=elapsed,
            ),
            1,
        )

    candidates = (
        _ARIA_ATTR_RE.findall(html)
        + _DATA_TESTID_RE.findall(html)
        + _ID_ATTR_RE.findall(html)
    )
    lowered_candidates = [c.lower() for c in candidates]
    hits = 0
    for token in case.fallback_tokens:
        if any(token.lower() in cand for cand in lowered_candidates):
            hits += 1
    healed = bool(case.fallback_tokens) and hits > 0
    confidence = (hits / len(case.fallback_tokens)) if case.fallback_tokens else 0.0
    elapsed = (time.perf_counter() - started) * 1000.0
    return (
        LocatorEvent(
            selector=case.target_selector,
            matched_directly=False,
            healed=healed,
            confidence=round(confidence, 3),
            duration_ms=elapsed,
        ),
        2 if healed else case.max_steps,
    )


def evaluate_case(case: BenchmarkCase) -> TaskMetricRecord:
    """Execute one synthetic :class:`BenchmarkCase` and return its metric record."""
    started = time.perf_counter()
    locator_event, steps_used = _resolve_selector_or_heal(case)

    ext_score: float | None = None
    succeeded = locator_event.resolved
    error: str | None = None if succeeded else f"Failed to resolve {case.target_selector}"

    if case.expected_items:
        extracted = extract_html_structured(case.html, mode="auto")
        predicted: list[str] = []
        for table in extracted["tables"]:
            for row in table["rows"]:
                predicted.extend(row)
        for link in extracted["links"]:
            if link["text"]:
                predicted.append(link["text"])
        for heading in extracted["headings"]:
            predicted.append(heading["text"])
        ext_score = extraction_f1(case.expected_items, predicted)
        steps_used += 1
        if ext_score < 0.5:
            succeeded = False
            error = f"Extraction F1 below threshold: {ext_score:.2f}"

    duration_ms = (time.perf_counter() - started) * 1000.0
    return TaskMetricRecord(
        task_id=case.case_id,
        category=case.category,
        succeeded=succeeded,
        steps_taken=steps_used,
        optimal_steps=case.optimal_steps,
        duration_ms=duration_ms,
        locator_events=(locator_event,),
        extraction_score=round(ext_score, 4) if ext_score is not None else None,
        error=error,
        metadata=dict(case.metadata),
    )


def default_benchmark_suite() -> list[BenchmarkCase]:
    """Return a curated set of synthetic tasks covering DOM, healing, and extraction."""
    return [
        BenchmarkCase(
            case_id="dom_login_direct",
            category="forms",
            html='<form><input id="email" /><button id="submit-login">Sign in</button></form>',
            target_selector="#submit-login",
            optimal_steps=1,
        ),
        BenchmarkCase(
            case_id="heal_checkout_renamed_id",
            category="self_healing",
            html='<main><button id="cta-v2" aria-label="Complete Checkout" data-testid="checkout-confirm">Buy</button></main>',
            target_selector="#checkout-btn",
            fallback_tokens=("checkout", "complete"),
            optimal_steps=2,
        ),
        BenchmarkCase(
            case_id="heal_search_box_aria",
            category="self_healing",
            html='<header><input id="q" aria-label="Search catalog" data-testid="search-input" /></header>',
            target_selector="#site-search",
            fallback_tokens=("search",),
            optimal_steps=2,
        ),
        BenchmarkCase(
            case_id="extract_pricing_table",
            category="extraction",
            html=(
                '<section id="pricing"><h2>Plans</h2>'
                '<table><tr><th>Tier</th><th>Price</th></tr>'
                '<tr><td>Starter</td><td>$19</td></tr>'
                '<tr><td>Pro</td><td>$49</td></tr></table></section>'
            ),
            target_selector="#pricing",
            expected_items=("Starter", "$19", "Pro", "$49"),
            optimal_steps=2,
        ),
        BenchmarkCase(
            case_id="extract_nav_links",
            category="extraction",
            html=(
                '<nav id="main-nav">'
                '<a href="/docs">Documentation</a>'
                '<a href="/pricing">Pricing</a>'
                '<a href="/status">Status</a></nav>'
            ),
            target_selector="#main-nav",
            expected_items=("Documentation", "Pricing", "Status"),
            optimal_steps=2,
        ),
    ]


def run_benchmark(cases: Sequence[BenchmarkCase], *, suite_name: str = "custom") -> BenchmarkReport:
    """Run ``cases`` and return a :class:`BenchmarkReport`."""
    records = [evaluate_case(case) for case in cases]
    summary = aggregate_metrics(records)
    return BenchmarkReport(suite_name=suite_name, summary=summary, records=records)


def run_default_benchmark() -> BenchmarkReport:
    """Run the built-in default synthetic web-task benchmark suite."""
    return run_benchmark(default_benchmark_suite(), suite_name="aiba-default-synthetic")
