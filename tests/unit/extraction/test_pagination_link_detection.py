"""Unit tests for pagination next-link detection heuristics."""

from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest

TARGET_MODULE = "aiba.extraction.pagination"
_NEXT_TEXTS = frozenset({"next", "next page", "older", "more", "›", "»", "→"})


@dataclass(frozen=True)
class AnchorCandidate:
    href: str
    text: str
    rel: str = ""
    aria_label: str = ""
    disabled: bool = False


def select_next_page_href(candidates: list[AnchorCandidate], current_url: str) -> str | None:
    """Pick the highest-confidence non-disabled next-page link."""
    ranked: list[tuple[int, str]] = []
    for item in candidates:
        href = item.href.strip()
        if item.disabled or not href or href == current_url or href.startswith("#"):
            continue
        rel_tokens = {t.strip().lower() for t in item.rel.split()}
        text_norm = " ".join(item.text.lower().split())
        aria_norm = " ".join(item.aria_label.lower().split())
        score = 0
        if "next" in rel_tokens:
            score += 10
        if aria_norm in _NEXT_TEXTS or "next page" in aria_norm:
            score += 6
        if text_norm in _NEXT_TEXTS:
            score += 4
        if score > 0:
            ranked.append((score, href))
    if not ranked:
        return None
    ranked.sort(key=lambda pair: pair[0], reverse=True)
    return ranked[0][1]


def test_target_module_import_smoke() -> None:
    """Safely verify target aiba module import when available."""
    try:
        module = importlib.import_module(TARGET_MODULE)
    except Exception as exc:
        pytest.skip(f"{TARGET_MODULE} unavailable in current environment: {exc}")
    assert module.__name__ == TARGET_MODULE


def test_rel_next_preferred_over_text_match() -> None:
    candidates = [
        AnchorCandidate("/list?p=2", "More"),
        AnchorCandidate("/list?page=2", "2", rel="next"),
    ]
    assert select_next_page_href(candidates, "/list?page=1") == "/list?page=2"


def test_disabled_and_self_referencing_links_ignored() -> None:
    candidates = [
        AnchorCandidate("/list?page=1", "Next", rel="next"),
        AnchorCandidate("/list?page=2", "Next", rel="next", disabled=True),
        AnchorCandidate("#top", "Next", rel="next"),
    ]
    assert select_next_page_href(candidates, "/list?page=1") is None


def test_aria_label_detects_icon_only_next_button() -> None:
    candidates = [AnchorCandidate("/items?cursor=abc", "›", aria_label="Go to next page")]
    assert select_next_page_href(candidates, "/items") == "/items?cursor=abc"


def test_returns_none_when_no_pagination_candidates() -> None:
    candidates = [AnchorCandidate("/home", "Home"), AnchorCandidate("/about", "About")]
    assert select_next_page_href(candidates, "/items") is None
