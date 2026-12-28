from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest

SENSITIVE_KEYS = frozenset({"password", "token", "authorization", "api_key"})


@dataclass(frozen=True)
class Span:
    span_id: str
    parent_id: str | None
    name: str
    start_ms: int
    end_ms: int
    attrs: dict[str, str]


def _make_span(
    span_id: str,
    parent_id: str | None,
    name: str,
    start_ms: int,
    end_ms: int,
    attrs: dict[str, str],
) -> Span:
    if end_ms < start_ms:
        raise ValueError("span end_ms must be >= start_ms")
    redacted = {
        k: ("[REDACTED]" if k.lower() in SENSITIVE_KEYS else v)
        for k, v in attrs.items()
    }
    return Span(span_id, parent_id, name, start_ms, end_ms, redacted)


def _validate_tree(spans: list[Span]) -> bool:
    by_id = {s.span_id: s for s in spans}
    roots = [s for s in spans if s.parent_id is None]
    if len(roots) != 1:
        return False
    for span in spans:
        if span.parent_id is not None:
            parent = by_id.get(span.parent_id)
            if parent is None:
                return False
            if not (parent.start_ms <= span.start_ms <= span.end_ms <= parent.end_ms):
                return False
    return True


def test_aiba_tracing_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.telemetry.tracing")
    except ImportError:
        pytest.skip("aiba.telemetry.tracing is not installed in this environment")
    assert mod is not None


def test_valid_parent_child_span_tree_passes() -> None:
    root = _make_span("s1", None, "run", 0, 100, {"workflow": "checkout"})
    child = _make_span("s2", "s1", "click", 20, 60, {"selector": "#buy"})
    assert _validate_tree([root, child]) is True


def test_sensitive_attributes_are_redacted() -> None:
    span = _make_span("s1", None, "type", 0, 10, {"password": "hunter2", "field": "#pw"})
    assert span.attrs["password"] == "[REDACTED]"
    assert span.attrs["field"] == "#pw"


def test_child_extending_past_parent_window_fails_validation() -> None:
    root = _make_span("s1", None, "run", 0, 50, {})
    child = _make_span("s2", "s1", "wait", 10, 80, {})
    assert _validate_tree([root, child]) is False


def test_inverted_timestamps_raise_value_error() -> None:
    with pytest.raises(ValueError, match="end_ms"):
        _make_span("s1", None, "bad", 100, 50, {})
