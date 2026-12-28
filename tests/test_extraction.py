"""Tests for structured extraction, F1 scoring, and politeness rate limiting."""

from __future__ import annotations

import importlib
import importlib.util

from aiba.api.middleware import InMemoryRateLimiter
from aiba.api.routes_workflows import extract_html_structured
from aiba.eval.metrics import extraction_f1


def test_table_extraction_respects_max_rows() -> None:
    rows = "".join(f"<tr><td>item-{i}</td><td>{i}</td></tr>" for i in range(10))
    html = f"<table><tr><th>Name</th><th>Qty</th></tr>{rows}</table>"
    result = extract_html_structured(html, mode="tables", max_rows=3)
    assert len(result["tables"]) == 1
    assert result["tables"][0]["headers"] == ["Name", "Qty"]
    assert len(result["tables"][0]["rows"]) == 3
    assert result["links"] == []
    assert result["headings"] == []


def test_extraction_f1_metrics() -> None:
    assert extraction_f1(["a", "b"], ["B", "a"]) == 1.0
    assert extraction_f1([], []) == 1.0
    assert extraction_f1(["a"], []) == 0.0
    score = extraction_f1(["a", "b", "c"], ["a", "b", "d"])
    assert round(score, 4) == 0.6667


def test_rate_limiter_sliding_window_politeness() -> None:
    clock = [0.0]
    limiter = InMemoryRateLimiter(max_requests=2, window_seconds=10.0, clock=lambda: clock[0])
    assert limiter.allow("client-1") == (True, 1)
    assert limiter.allow("client-1") == (True, 0)
    assert limiter.allow("client-1") == (False, 0)
    assert limiter.allow("client-2") == (True, 1)

    clock[0] = 10.1
    assert limiter.allow("client-1") == (True, 1)
    limiter.reset("client-1")
    assert limiter.allow("client-1") == (True, 1)


def test_extraction_package_importable_when_present() -> None:
    spec = importlib.util.find_spec("aiba.extraction")
    if spec is None:
        return
    module = importlib.import_module("aiba.extraction")
    assert module is not None
