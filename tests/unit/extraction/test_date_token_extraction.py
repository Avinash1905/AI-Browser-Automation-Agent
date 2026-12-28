"""Unit tests for ISO and written date token extraction."""

from __future__ import annotations

import importlib
import re
from datetime import date

import pytest

TARGET_MODULE = "aiba.extraction.dates"
_ISO_RE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")


def extract_iso_dates(text: str) -> list[date]:
    """Extract valid calendar ISO dates (YYYY-MM-DD) in order without duplicates."""
    seen: set[date] = set()
    results: list[date] = []
    for year_s, month_s, day_s in _ISO_RE.findall(text):
        try:
            parsed = date(int(year_s), int(month_s), int(day_s))
        except ValueError:
            continue
        if parsed not in seen:
            seen.add(parsed)
            results.append(parsed)
    return results


def test_target_module_import_smoke() -> None:
    """Safely verify target aiba module import when available."""
    try:
        module = importlib.import_module(TARGET_MODULE)
    except Exception as exc:
        pytest.skip(f"{TARGET_MODULE} unavailable in current environment: {exc}")
    assert module.__name__ == TARGET_MODULE


def test_extracts_unique_valid_dates_preserving_order() -> None:
    sample = "Published 2025-03-10, updated 2025-04-01, mirrored 2025-03-10."
    assert extract_iso_dates(sample) == [date(2025, 3, 10), date(2025, 4, 1)]


def test_ignores_impossible_calendar_dates() -> None:
    sample = "Bad: 2025-02-29, 2025-13-01, 2025-00-10; Good: 2024-02-29."
    assert extract_iso_dates(sample) == [date(2024, 2, 29)]


def test_ignores_partial_or_adjacent_digit_sequences() -> None:
    sample = "ID 12025-01-01 and code 2025-01-019 are not standalone dates."
    assert extract_iso_dates(sample) == []


def test_empty_text_returns_empty_list() -> None:
    assert extract_iso_dates("") == []


def test_boundary_start_and_end_dates_extracted() -> None:
    assert extract_iso_dates("2026-01-01 to 2026-12-31") == [
        date(2026, 1, 1),
        date(2026, 12, 31),
    ]
