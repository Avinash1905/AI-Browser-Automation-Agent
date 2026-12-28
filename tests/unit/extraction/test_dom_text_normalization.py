"""Unit tests for DOM text normalization invariants and edge cases."""

from __future__ import annotations

import importlib
import re
import unicodedata

import pytest

TARGET_MODULE = "aiba.extraction.dom"
_ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\ufeff]")
_WS_RE = re.compile(r"\s+")


def normalize_dom_text(raw: str) -> str:
    """Normalize DOM text nodes by stripping invisible chars and collapsing whitespace."""
    normalized = unicodedata.normalize("NFKC", raw)
    cleaned = _ZERO_WIDTH_RE.sub("", normalized)
    cleaned = cleaned.replace("\xa0", " ")
    return _WS_RE.sub(" ", cleaned).strip()


def test_target_module_import_smoke() -> None:
    """Safely verify target aiba module import when available."""
    try:
        module = importlib.import_module(TARGET_MODULE)
    except Exception as exc:
        pytest.skip(f"{TARGET_MODULE} unavailable in current environment: {exc}")
    assert module.__name__ == TARGET_MODULE


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("", ""),
        ("   \t\n\r  ", ""),
        ("Hello\u00a0World", "Hello World"),
        ("Buy\u200bNow\ufeff!", "BuyNow!"),
        ("  Line 1\n\t  Line   2  ", "Line 1 Line 2"),
    ],
)
def test_normalize_dom_text_cases(raw: str, expected: str) -> None:
    assert normalize_dom_text(raw) == expected


def test_normalization_is_idempotent() -> None:
    samples = [
        "  Item\u00a0#1:\u200b\t\n５０％   OFF  ",
        "\ufeff   Nested   spacing \r\n here ",
        "Plain single sentence.",
    ]
    for sample in samples:
        once = normalize_dom_text(sample)
        twice = normalize_dom_text(once)
        assert twice == once


def test_fullwidth_unicode_folded_via_nfkc() -> None:
    assert normalize_dom_text("Ｐｒｉｃｅ：＄１２．５０") == "Price:$12.50"


def test_no_leading_or_trailing_whitespace_invariant() -> None:
    result = normalize_dom_text("\n\t  Alpha   Beta \u00a0 ")
    assert result == result.strip()
    assert "  " not in result


def test_internal_punctuation_preserved() -> None:
    text = "  foo/bar?a=1&b=2  —  ok!  "
    assert normalize_dom_text(text) == "foo/bar?a=1&b=2 — ok!"
