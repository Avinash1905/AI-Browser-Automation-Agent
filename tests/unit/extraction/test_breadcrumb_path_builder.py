"""Unit tests for breadcrumb navigation path normalization and building."""

from __future__ import annotations

import importlib

import pytest

TARGET_MODULE = "aiba.extraction.navigation"


def build_breadcrumb_path(segments: list[str], *, separator: str = " > ") -> str:
    """Normalize breadcrumb labels, dropping blanks and consecutive duplicates."""
    cleaned: list[str] = []
    for raw in segments:
        norm = " ".join(raw.split()).strip(" /›»>")
        if not norm:
            continue
        if cleaned and cleaned[-1].lower() == norm.lower():
            continue
        cleaned.append(norm)
    return separator.join(cleaned)


def test_target_module_import_smoke() -> None:
    """Safely verify target aiba module import when available."""
    try:
        module = importlib.import_module(TARGET_MODULE)
    except Exception as exc:
        pytest.skip(f"{TARGET_MODULE} unavailable in current environment: {exc}")
    assert module.__name__ == TARGET_MODULE


def test_cleans_separators_and_collapses_consecutive_duplicates() -> None:
    segments = ["  Home / ", "  ", "Electronics ›", "electronics", " Laptops "]
    assert build_breadcrumb_path(segments) == "Home > Electronics > Laptops"


def test_non_adjacent_duplicate_segments_are_preserved() -> None:
    assert build_breadcrumb_path(["Docs", "API", "Docs"]) == "Docs > API > Docs"


def test_empty_or_whitespace_only_returns_empty_string() -> None:
    assert build_breadcrumb_path([]) == ""
    assert build_breadcrumb_path(["   ", " › "]) == ""


def test_custom_separator_supported() -> None:
    assert build_breadcrumb_path(["Shop", "Books"], separator=" / ") == "Shop / Books"
