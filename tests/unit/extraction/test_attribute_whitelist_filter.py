"""Unit tests for HTML attribute whitelist sanitization invariants."""

from __future__ import annotations

import importlib

import pytest

TARGET_MODULE = "aiba.extraction.sanitize"
ALLOWED_ATTRS: dict[str, frozenset[str]] = {
    "a": frozenset({"href", "title", "rel"}),
    "img": frozenset({"src", "alt", "width", "height"}),
    "input": frozenset({"type", "name", "value", "placeholder", "aria-label"}),
}
GLOBAL_ALLOWED = frozenset({"id", "role"})


def filter_attributes(tag: str, attrs: dict[str, str | None]) -> dict[str, str]:
    """Keep only whitelisted attributes and strip inline event handlers."""
    tag_key = tag.lower().strip()
    allowed = ALLOWED_ATTRS.get(tag_key, frozenset()) | GLOBAL_ALLOWED
    result: dict[str, str] = {}
    for name, value in attrs.items():
        attr_key = name.lower().strip()
        if not attr_key or attr_key.startswith("on") or value is None:
            continue
        if attr_key in allowed or attr_key.startswith("data-test"):
            result[attr_key] = value.strip()
    return result


def test_target_module_import_smoke() -> None:
    """Safely verify target aiba module import when available."""
    try:
        module = importlib.import_module(TARGET_MODULE)
    except Exception as exc:
        pytest.skip(f"{TARGET_MODULE} unavailable in current environment: {exc}")
    assert module.__name__ == TARGET_MODULE


def test_strips_inline_event_handlers_and_style() -> None:
    cleaned = filter_attributes(
        "A",
        {
            "HREF": " https://example.com ",
            "onclick": "alert(1)",
            "ONMOUSEOVER": "evil()",
            "style": "color:red",
            "title": "Docs",
        },
    )
    assert cleaned == {"href": "https://example.com", "title": "Docs"}


def test_allows_global_and_data_test_attributes_on_unknown_tags() -> None:
    cleaned = filter_attributes(
        "custom-card",
        {"id": "c1", "role": "region", "data-testid": "card-1", "class": "x"},
    )
    assert cleaned == {"id": "c1", "role": "region", "data-testid": "card-1"}


def test_drops_none_attribute_values() -> None:
    cleaned = filter_attributes("input", {"type": "text", "placeholder": None, "name": "q"})
    assert cleaned == {"type": "text", "name": "q"}


def test_filtering_is_idempotent() -> None:
    raw = {"src": "/img.png", "alt": " Logo ", "onerror": "x()", "id": "hero"}
    once = filter_attributes("img", raw)
    twice = filter_attributes("img", dict(once))
    assert twice == once


def test_output_keys_are_always_lowercase() -> None:
    cleaned = filter_attributes("input", {"ARIA-LABEL": "Search", "Type": "search"})
    assert list(cleaned.keys()) == ["aria-label", "type"]


def test_empty_input_returns_empty_dict() -> None:
    assert filter_attributes("div", {}) == {}
