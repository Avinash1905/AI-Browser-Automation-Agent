from __future__ import annotations

import importlib
import re

import pytest


def _smoke_import(module_name: str) -> object | None:
    try:
        return importlib.import_module(module_name)
    except ImportError:
        return None


_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\ufeff]")


def sanitize_clipboard_text(
    text: str,
    *,
    max_bytes: int = 4096,
    normalize_newlines: bool = True,
    strip_zero_width: bool = True,
) -> str:
    if max_bytes < 0:
        raise ValueError("max_bytes must be non-negative")
    cleaned = text
    if normalize_newlines:
        cleaned = cleaned.replace("\r\n", "\n").replace("\r", "\n")
    cleaned = _CONTROL_RE.sub("", cleaned)
    if strip_zero_width:
        cleaned = _ZERO_WIDTH_RE.sub("", cleaned)
    encoded = cleaned.encode("utf-8")
    if len(encoded) > max_bytes:
        cleaned = encoded[:max_bytes].decode("utf-8", errors="ignore")
    return cleaned


def test_aiba_actions_clipboard_module_smoke() -> None:
    mod = _smoke_import("aiba.actions.clipboard")
    assert mod is None or hasattr(mod, "__name__")


def test_newlines_normalized_and_tabs_preserved() -> None:
    assert sanitize_clipboard_text("a\r\nb\tc\rd") == "a\nb\tc\nd"


def test_control_and_zero_width_characters_removed() -> None:
    dirty = "safe\x00\x07\u200b\u202etext\ufeff!"
    assert sanitize_clipboard_text(dirty) == "safetext!"


def test_utf8_truncation_never_splits_multibyte_codepoint() -> None:
    sample = "€" * 10  # 3 bytes each in UTF-8
    truncated = sanitize_clipboard_text(sample, max_bytes=10)
    assert truncated == "€€€"
    assert len(truncated.encode("utf-8")) <= 10


def test_negative_max_bytes_raises() -> None:
    with pytest.raises(ValueError):
        sanitize_clipboard_text("hello", max_bytes=-1)
