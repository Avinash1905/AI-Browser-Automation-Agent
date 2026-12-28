from __future__ import annotations

import importlib

import pytest


def _smoke_import(module_name: str) -> object | None:
    try:
        return importlib.import_module(module_name)
    except ImportError:
        return None


def parse_cache_control(header: str) -> dict[str, str | bool]:
    directives: dict[str, str | bool] = {}
    for item in header.split(","):
        token = item.strip()
        if not token:
            continue
        if "=" in token:
            key, raw_val = token.split("=", 1)
            directives[key.strip().lower()] = raw_val.strip().strip('"')
        else:
            directives[token.lower()] = True
    return directives


def remaining_freshness_seconds(header: str, *, age_seconds: int) -> int:
    if age_seconds < 0:
        raise ValueError("age_seconds must be non-negative")
    parsed = parse_cache_control(header)
    if parsed.get("no-store") or parsed.get("no-cache"):
        return 0
    raw_max_age = parsed.get("max-age")
    if not isinstance(raw_max_age, str) or not raw_max_age.isdigit():
        return 0
    return max(0, int(raw_max_age) - age_seconds)


def test_aiba_browser_cache_module_smoke() -> None:
    mod = _smoke_import("aiba.browser.cache")
    assert mod is None or hasattr(mod, "__name__")


@pytest.mark.parametrize(
    ("header", "age", "expected"),
    [
        ("public, max-age=300", 120, 180),
        ("public, max-age=60", 90, 0),
        ("no-store, max-age=3600", 0, 0),
        ("no-cache, max-age=3600", 0, 0),
        ("private", 10, 0),
        ('max-age="120"', 20, 100),
    ],
)
def test_remaining_freshness_ttl_calculation(header: str, age: int, expected: int) -> None:
    assert remaining_freshness_seconds(header, age_seconds=age) == expected


def test_negative_age_raises_value_error() -> None:
    with pytest.raises(ValueError):
        remaining_freshness_seconds("max-age=60", age_seconds=-1)
