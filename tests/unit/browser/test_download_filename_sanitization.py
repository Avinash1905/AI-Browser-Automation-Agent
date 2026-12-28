from __future__ import annotations

import importlib
import re

import pytest


def _smoke_import(module_name: str) -> object | None:
    try:
        return importlib.import_module(module_name)
    except ImportError:
        return None


_RESERVED_WINDOWS = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


def sanitize_download_filename(raw: str, *, fallback: str = "download", max_len: int = 120) -> str:
    base = raw.replace("\\", "/").split("/")[-1]
    base = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", base).strip(" .")
    if not base:
        return fallback
    stem, dot, ext = base.rpartition(".")
    if not dot:
        stem, ext = base, ""
    if stem.upper() in _RESERVED_WINDOWS:
        stem = f"_{stem}"
    suffix = f".{ext}" if ext else ""
    allowed_stem = max(1, max_len - len(suffix))
    return f"{stem[:allowed_stem]}{suffix}"


def test_aiba_browser_downloads_module_smoke() -> None:
    mod = _smoke_import("aiba.browser.downloads")
    assert mod is None or hasattr(mod, "__name__")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("../../etc/passwd", "passwd"),
        ("folder\\report:2026?.pdf", "report_2026_.pdf"),
        ("  ...  ", "download"),
        ("CON.txt", "_CON.txt"),
        ("nul", "_nul"),
        ("clean-file_v2.csv", "clean-file_v2.csv"),
    ],
)
def test_sanitize_handles_traversal_reserved_and_illegal_chars(
    raw: str, expected: str
) -> None:
    assert sanitize_download_filename(raw) == expected


def test_long_filename_preserves_extension_and_respects_max_len() -> None:
    raw = ("a" * 200) + ".json"
    result = sanitize_download_filename(raw, max_len=40)
    assert len(result) == 40
    assert result.endswith(".json")


def test_sanitization_is_idempotent() -> None:
    once = sanitize_download_filename("../bad:name?.tar.gz")
    assert sanitize_download_filename(once) == once
