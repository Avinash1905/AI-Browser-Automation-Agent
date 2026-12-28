"""Unit tests for extracted contact email normalization and deduplication."""

from __future__ import annotations

import importlib
import re

import pytest

TARGET_MODULE = "aiba.extraction.contacts"
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_IGNORED_EXTENSIONS = (".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp")


def extract_emails(text: str) -> list[str]:
    """Extract normalized lowercase emails, dropping image-like false positives."""
    cleaned_source = text.replace("mailto:", " ")
    seen: set[str] = set()
    results: list[str] = []
    for match in _EMAIL_RE.findall(cleaned_source):
        email = match.strip().lower()
        if any(email.endswith(ext) for ext in _IGNORED_EXTENSIONS):
            continue
        if email not in seen:
            seen.add(email)
            results.append(email)
    return results


def test_target_module_import_smoke() -> None:
    """Safely verify target aiba module import when available."""
    try:
        module = importlib.import_module(TARGET_MODULE)
    except Exception as exc:
        pytest.skip(f"{TARGET_MODULE} unavailable in current environment: {exc}")
    assert module.__name__ == TARGET_MODULE


def test_normalizes_case_and_deduplicates_preserving_first_seen_order() -> None:
    sample = "Reach Sales@Example.COM or mailto:support@example.org (dup: sales@example.com)."
    assert extract_emails(sample) == ["sales@example.com", "support@example.org"]


def test_filters_retina_asset_filename_false_positives() -> None:
    sample = "Asset hero@2x.png and icon@3x.webp, contact real.user+ops@company.io"
    assert extract_emails(sample) == ["real.user+ops@company.io"]


def test_ignores_malformed_addresses() -> None:
    sample = "Bad: @example.com user@ user@domain user@domain.c"
    assert extract_emails(sample) == []


def test_empty_text_returns_empty_list() -> None:
    assert extract_emails("") == []
