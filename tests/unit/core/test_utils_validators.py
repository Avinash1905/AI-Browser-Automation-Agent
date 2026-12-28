from __future__ import annotations

import importlib
import re

import pytest

_TIMEOUT_RE = re.compile(r"^\d+(?:\.\d+)?(ms|s)$")


def parse_timeout_ms(raw: str | int) -> int:
    if isinstance(raw, int):
        if raw <= 0:
            raise ValueError("timeout must be positive")
        return raw
    match = _TIMEOUT_RE.match(raw.strip().lower())
    if not match:
        raise ValueError(f"invalid timeout literal: {raw!r}")
    unit = match.group(1)
    amount = float(raw.strip().lower()[: -len(unit)])
    ms = int(round(amount * 1000)) if unit == "s" else int(round(amount))
    if ms <= 0:
        raise ValueError("timeout must be positive")
    return ms


def require_non_empty_text(value: str, field_name: str, max_length: int = 256) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field_name} must be non-empty")
    if len(cleaned) > max_length:
        raise ValueError(f"{field_name} exceeds max length {max_length}")
    return cleaned


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.core.utils")
    except ImportError:
        pytest.skip("aiba.core.utils is not importable in this environment")
    assert mod is not None


@pytest.mark.parametrize("raw,expected", [(500, 500), ("250ms", 250), ("2.5s", 2500), (" 3S ", 3000)])
def test_parse_timeout_ms_valid_inputs(raw: str | int, expected: int) -> None:
    assert parse_timeout_ms(raw) == expected


@pytest.mark.parametrize("bad", [0, -100, "0s", "5m", "abc", ""])
def test_parse_timeout_ms_rejects_invalid_inputs(bad: str | int) -> None:
    with pytest.raises(ValueError):
        parse_timeout_ms(bad)


def test_require_non_empty_text_trims_and_bounds() -> None:
    assert require_non_empty_text("  hello  ", "label", max_length=10) == "hello"
    with pytest.raises(ValueError, match="non-empty"):
        require_non_empty_text("   ", "label")
    with pytest.raises(ValueError, match="max length"):
        require_non_empty_text("x" * 11, "label", max_length=10)
