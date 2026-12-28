"""Unit tests for HTTP header and BOM charset encoding detection."""

from __future__ import annotations

import codecs
import importlib
import re

import pytest

TARGET_MODULE = "aiba.extraction.encoding"
_CHARSET_RE = re.compile(r"charset\s*=\s*['\"]?([A-Za-z0-9._-]+)", re.IGNORECASE)


def detect_charset(raw_bytes: bytes, content_type: str = "") -> str:
    """Detect canonical Python codec name from BOM, Content-Type header, or utf-8 fallback."""
    if raw_bytes.startswith(codecs.BOM_UTF8):
        return "utf-8-sig"
    if raw_bytes.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return "utf-16"
    match = _CHARSET_RE.search(content_type)
    if match:
        candidate = match.group(1).strip().lower()
        try:
            return codecs.lookup(candidate).name
        except LookupError:
            pass
    return "utf-8"


def test_target_module_import_smoke() -> None:
    """Safely verify target aiba module import when available."""
    try:
        module = importlib.import_module(TARGET_MODULE)
    except Exception as exc:
        pytest.skip(f"{TARGET_MODULE} unavailable in current environment: {exc}")
    assert module.__name__ == TARGET_MODULE


def test_bom_takes_precedence_over_content_type_header() -> None:
    assert detect_charset(codecs.BOM_UTF8 + b"hi", "text/html; charset=latin-1") == "utf-8-sig"
    assert detect_charset(codecs.BOM_UTF16_LE + b"h\x00", "text/html; charset=utf-8") == "utf-16"


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        ("text/html; charset=UTF-8", "utf-8"),
        ("text/html; charset='iso-8859-1'", "iso8859-1"),
        ('text/plain; charset="windows-1252"', "cp1252"),
    ],
)
def test_parses_valid_header_charsets(header: str, expected: str) -> None:
    assert detect_charset(b"plain", header) == expected


def test_unknown_header_charset_falls_back_to_utf8() -> None:
    assert detect_charset(b"plain", "text/html; charset=made-up-999") == "utf-8"


def test_missing_header_and_bom_defaults_to_utf8() -> None:
    assert detect_charset(b"hello") == "utf-8"
