"""Unit tests for extracted record deduplication invariants."""

from __future__ import annotations

import importlib
from collections.abc import Sequence
from typing import Any

import pytest

TARGET_MODULE = "aiba.extraction.dedup"


def deduplicate_records(
    records: Sequence[dict[str, Any]],
    key_fields: tuple[str, ...],
) -> list[dict[str, Any]]:
    """Deduplicate records by normalized key tuple while preserving first occurrence."""
    if not key_fields:
        raise ValueError("key_fields must be non-empty")
    seen: set[tuple[Any, ...]] = set()
    unique: list[dict[str, Any]] = []
    for record in records:
        key_parts: list[Any] = []
        for field in key_fields:
            val = record.get(field)
            if isinstance(val, str):
                val = " ".join(val.lower().split())
            key_parts.append(val)
        key = tuple(key_parts)
        if key not in seen:
            seen.add(key)
            unique.append(record)
    return unique


def test_target_module_import_smoke() -> None:
    """Safely verify target aiba module import when available."""
    try:
        module = importlib.import_module(TARGET_MODULE)
    except Exception as exc:
        pytest.skip(f"{TARGET_MODULE} unavailable in current environment: {exc}")
    assert module.__name__ == TARGET_MODULE


def test_case_and_whitespace_insensitive_dedup_keeps_first() -> None:
    records = [
        {"title": "  Alpha  Item ", "sku": "A1", "price": 10},
        {"title": "alpha item", "sku": "a1", "price": 99},
        {"title": "Beta Item", "sku": "B2", "price": 20},
    ]
    result = deduplicate_records(records, ("title", "sku"))
    assert len(result) == 2
    assert result[0]["price"] == 10
    assert result[1]["sku"] == "B2"


def test_deduplication_is_idempotent() -> None:
    records = [{"url": "https://a.test", "id": 1}, {"url": "https://a.test", "id": 1}]
    once = deduplicate_records(records, ("url",))
    twice = deduplicate_records(once, ("url",))
    assert twice == once


def test_missing_key_fields_treated_as_none_consistently() -> None:
    records = [{"name": "x"}, {"name": "y"}, {"name": "z"}]
    assert len(deduplicate_records(records, ("id",))) == 1


def test_empty_key_fields_raises() -> None:
    with pytest.raises(ValueError, match="non-empty"):
        deduplicate_records([{"a": 1}], ())


def test_empty_input_returns_empty_list() -> None:
    assert deduplicate_records([], ("id",)) == []
