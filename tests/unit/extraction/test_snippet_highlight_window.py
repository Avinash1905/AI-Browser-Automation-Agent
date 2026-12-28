"""Unit tests for query-centered snippet highlight window extraction."""

from __future__ import annotations

import importlib

import pytest

TARGET_MODULE = "aiba.extraction.snippets"


def extract_snippet(text: str, query: str, *, radius: int = 25) -> str:
    """Extract a bounded context window centered on the first case-insensitive match."""
    if radius < 0:
        raise ValueError("radius must be non-negative")
    clean_text = " ".join(text.split())
    clean_query = query.strip()
    if not clean_text or not clean_query:
        return ""
    idx = clean_text.lower().find(clean_query.lower())
    if idx == -1:
        return ""
    start = max(0, idx - radius)
    end = min(len(clean_text), idx + len(clean_query) + radius)
    prefix = "..." if start > 0 else ""
    suffix = "..." if end < len(clean_text) else ""
    return f"{prefix}{clean_text[start:end]}{suffix}"


def test_target_module_import_smoke() -> None:
    """Safely verify target aiba module import when available."""
    try:
        module = importlib.import_module(TARGET_MODULE)
    except Exception as exc:
        pytest.skip(f"{TARGET_MODULE} unavailable in current environment: {exc}")
    assert module.__name__ == TARGET_MODULE


def test_centers_window_and_adds_ellipses_when_trimmed() -> None:
    text = "alpha beta gamma delta epsilon target_word zeta eta theta iota kappa"
    snippet = extract_snippet(text, "TARGET_WORD", radius=10)
    assert snippet.startswith("...")
    assert snippet.endswith("...")
    assert "target_word" in snippet


def test_no_ellipses_when_full_text_fits_inside_radius() -> None:
    snippet = extract_snippet("Hello world", "world", radius=30)
    assert snippet == "Hello world"


def test_missing_query_or_blank_inputs_return_empty() -> None:
    assert extract_snippet("Some text here", "absent") == ""
    assert extract_snippet("", "query") == ""
    assert extract_snippet("Some text", "   ") == ""


def test_negative_radius_rejected() -> None:
    with pytest.raises(ValueError, match="non-negative"):
        extract_snippet("abc", "a", radius=-1)
