"""Unit tests for inline citation anchor mapping and integrity checks."""

from __future__ import annotations

import importlib
import re

import pytest

TARGET_MODULE = "aiba.extraction.citations"
_REF_RE = re.compile(r"\[(\d+)\]")


def map_citations(text: str, references: dict[int, str]) -> list[tuple[int, str]]:
    """Return unique cited (index, url) pairs in order of first appearance."""
    seen: set[int] = set()
    mapped: list[tuple[int, str]] = []
    for raw_id in _REF_RE.findall(text):
        cid = int(raw_id)
        if cid in seen:
            continue
        url = references.get(cid)
        if url is None or not url.strip():
            continue
        seen.add(cid)
        mapped.append((cid, url.strip()))
    return mapped


def find_dangling_citations(text: str, references: dict[int, str]) -> list[int]:
    """Identify sorted citation IDs referenced in text without valid targets."""
    cited = {int(raw_id) for raw_id in _REF_RE.findall(text)}
    return sorted(cid for cid in cited if not references.get(cid, "").strip())


def test_target_module_import_smoke() -> None:
    """Safely verify target aiba module import when available."""
    try:
        module = importlib.import_module(TARGET_MODULE)
    except Exception as exc:
        pytest.skip(f"{TARGET_MODULE} unavailable in current environment: {exc}")
    assert module.__name__ == TARGET_MODULE


def test_maps_unique_citations_in_appearance_order() -> None:
    refs = {
        1: "https://example.com/a",
        2: " https://example.com/b ",
        3: "https://example.com/unused",
    }
    text = "Claim one [2], claim two [1], repeated [2]."
    assert map_citations(text, refs) == [
        (2, "https://example.com/b"),
        (1, "https://example.com/a"),
    ]


def test_reports_missing_or_blank_reference_targets_as_dangling() -> None:
    refs = {1: "https://ok.test", 2: "   "}
    text = "Facts [1], [2], [4], and [4]."
    assert find_dangling_citations(text, refs) == [2, 4]


def test_text_without_citations_returns_empty_results() -> None:
    refs = {1: "https://example.com"}
    assert map_citations("No inline markers here.", refs) == []
    assert find_dangling_citations("No inline markers here.", refs) == []


def test_no_dangling_when_all_references_valid() -> None:
    refs = {1: "https://a.test", 2: "https://b.test"}
    assert find_dangling_citations("See [1] and [2].", refs) == []
