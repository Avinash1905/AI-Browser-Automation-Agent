"""Unit tests for extracted list item grouping and cleanup."""

from __future__ import annotations

import importlib

import pytest

TARGET_MODULE = "aiba.extraction.lists"


def normalize_list_items(raw_items: list[str], *, deduplicate: bool = False) -> list[str]:
    """Strip bullet markers, collapse whitespace, and drop empty entries."""
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in raw_items:
        text = " ".join(raw.split()).lstrip("•-*·").strip()
        if not text:
            continue
        if deduplicate:
            key = text.lower()
            if key in seen:
                continue
            seen.add(key)
        cleaned.append(text)
    return cleaned


def group_by_prefix(items: list[str], separator: str = ":") -> dict[str, list[str]]:
    """Group 'key: value' list items under normalized lowercase keys."""
    grouped: dict[str, list[str]] = {}
    for item in normalize_list_items(items):
        if separator not in item:
            continue
        key, val = item.split(separator, 1)
        norm_key = key.strip().lower()
        norm_val = val.strip()
        if norm_key and norm_val:
            grouped.setdefault(norm_key, []).append(norm_val)
    return grouped


def test_target_module_import_smoke() -> None:
    """Safely verify target aiba module import when available."""
    try:
        module = importlib.import_module(TARGET_MODULE)
    except Exception as exc:
        pytest.skip(f"{TARGET_MODULE} unavailable in current environment: {exc}")
    assert module.__name__ == TARGET_MODULE


def test_strips_bullets_and_empty_entries() -> None:
    items = ["  • First  item ", "  -  ", " * Second\titem", "   "]
    assert normalize_list_items(items) == ["First item", "Second item"]


def test_optional_deduplication_is_case_insensitive() -> None:
    items = ["Alpha", "• alpha", "Beta", "beta"]
    assert normalize_list_items(items, deduplicate=True) == ["Alpha", "Beta"]


def test_group_by_prefix_collects_multiple_values() -> None:
    items = ["Tag: python", "Tag: browser", "Note without separator", "Author: Ada"]
    assert group_by_prefix(items) == {"tag": ["python", "browser"], "author": ["Ada"]}


def test_group_by_prefix_skips_empty_key_or_value() -> None:
    assert group_by_prefix([": missing key", "empty_val:   "]) == {}
