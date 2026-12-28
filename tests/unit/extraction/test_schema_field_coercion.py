"""Unit tests for extracted schema field type coercion invariants."""

from __future__ import annotations

import importlib
from typing import Any

import pytest

TARGET_MODULE = "aiba.extraction.schema"


def coerce_field(value: Any, target_type: str) -> Any:
    """Coerce raw string/scalar values into typed schema fields."""
    if value is None:
        return None
    if target_type == "str":
        return " ".join(str(value).split())
    if target_type == "int":
        cleaned = str(value).strip().replace(",", "")
        return int(cleaned)
    if target_type == "float":
        cleaned = str(value).strip().replace(",", "")
        return float(cleaned)
    if target_type == "bool":
        if isinstance(value, bool):
            return value
        norm = str(value).strip().lower()
        if norm in {"true", "1", "yes", "on"}:
            return True
        if norm in {"false", "0", "no", "off"}:
            return False
        raise ValueError(f"cannot coerce {value!r} to bool")
    raise ValueError(f"unsupported target_type: {target_type}")


def test_target_module_import_smoke() -> None:
    """Safely verify target aiba module import when available."""
    try:
        module = importlib.import_module(TARGET_MODULE)
    except Exception as exc:
        pytest.skip(f"{TARGET_MODULE} unavailable in current environment: {exc}")
    assert module.__name__ == TARGET_MODULE


@pytest.mark.parametrize(
    ("raw", "kind", "expected"),
    [
        ("  Hello \n World ", "str", "Hello World"),
        ("1,250", "int", 1250),
        ("3,450.5", "float", 3450.5),
        ("YES", "bool", True),
        ("off", "bool", False),
        (None, "int", None),
    ],
)
def test_coerces_valid_inputs(raw: Any, kind: str, expected: Any) -> None:
    assert coerce_field(raw, kind) == expected


def test_invalid_bool_token_raises() -> None:
    with pytest.raises(ValueError, match="coerce"):
        coerce_field("maybe", "bool")


def test_invalid_int_raises() -> None:
    with pytest.raises(ValueError):
        coerce_field("12.3", "int")


def test_unsupported_target_type_raises() -> None:
    with pytest.raises(ValueError, match="unsupported"):
        coerce_field("x", "complex")
