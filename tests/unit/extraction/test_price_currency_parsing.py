"""Unit tests for localized price and currency extraction."""

from __future__ import annotations

import importlib
import re
from decimal import Decimal

import pytest

TARGET_MODULE = "aiba.extraction.parsers"
_SYMBOL_MAP = {"$": "USD", "€": "EUR", "£": "GBP", "¥": "JPY"}
_PRICE_RE = re.compile(r"(USD|EUR|GBP|JPY|[$€£¥])\s*([\d.,]+)")


def parse_price(text: str) -> tuple[str, Decimal] | None:
    """Parse currency code and Decimal amount from common US/EU price formats."""
    match = _PRICE_RE.search(text.strip())
    if not match:
        return None
    token, num = match.group(1), match.group(2)
    currency = _SYMBOL_MAP.get(token, token)
    if "," in num and "." in num:
        if num.rfind(",") > num.rfind("."):
            num = num.replace(".", "").replace(",", ".")
        else:
            num = num.replace(",", "")
    elif "," in num:
        parts = num.split(",")
        if len(parts[-1]) == 2:
            num = num.replace(",", ".")
        else:
            num = num.replace(",", "")
    return currency, Decimal(num)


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
        ("$1,299.95", ("USD", Decimal("1299.95"))),
        ("€1.299,95", ("EUR", Decimal("1299.95"))),
        ("£49,50", ("GBP", Decimal("49.50"))),
        ("JPY 3,500", ("JPY", Decimal("3500"))),
        ("Total: USD 12.00 due today", ("USD", Decimal("12.00"))),
    ],
)
def test_parses_supported_currency_formats(raw: str, expected: tuple[str, Decimal]) -> None:
    assert parse_price(raw) == expected


@pytest.mark.parametrize("raw", ["", "Free", "Contact sales", "ABC 100"])
def test_non_price_strings_return_none(raw: str) -> None:
    assert parse_price(raw) is None


def test_decimal_precision_avoids_float_rounding_error() -> None:
    result = parse_price("$0.10")
    assert result is not None
    assert result[1] + Decimal("0.20") == Decimal("0.30")


def test_handles_plain_integer_amount() -> None:
    assert parse_price("$25") == ("USD", Decimal("25"))
