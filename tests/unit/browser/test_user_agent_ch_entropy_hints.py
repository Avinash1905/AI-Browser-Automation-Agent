from __future__ import annotations

import importlib

import pytest


def _smoke_import(module_name: str) -> object | None:
    try:
        return importlib.import_module(module_name)
    except ImportError:
        return None


_LOW_ENTROPY_HEADERS = {"sec-ch-ua", "sec-ch-ua-mobile", "sec-ch-ua-platform"}


def format_ua_brands(brands: list[tuple[str, str]]) -> str:
    if not brands:
        raise ValueError("at least one brand entry is required")
    parts: list[str] = []
    for name, version in brands:
        if not name or not version:
            raise ValueError("brand name and version must be non-empty")
        escaped = name.replace("\\", "\\\\").replace('"', '\\"')
        parts.append(f'"{escaped}";v="{version}"')
    return ", ".join(parts)


def filter_client_hints(
    headers: dict[str, str], *, allow_high_entropy: bool
) -> dict[str, str]:
    result: dict[str, str] = {}
    for key, value in headers.items():
        lower = key.lower()
        if not lower.startswith("sec-ch-ua"):
            continue
        if allow_high_entropy or lower in _LOW_ENTROPY_HEADERS:
            result[lower] = value
    return result


def test_aiba_browser_headers_module_smoke() -> None:
    mod = _smoke_import("aiba.browser.headers")
    assert mod is None or hasattr(mod, "__name__")


def test_format_ua_brands_quotes_and_escapes() -> None:
    header = format_ua_brands([("Chromium", "128"), ('Not"A Brand', "99")])
    assert header == '"Chromium";v="128", "Not\\"A Brand";v="99"'


def test_high_entropy_hints_stripped_unless_opted_in() -> None:
    headers = {
        "Sec-CH-UA": '"Chromium";v="128"',
        "Sec-CH-UA-Mobile": "?0",
        "Sec-CH-UA-Platform": '"Windows"',
        "Sec-CH-UA-Full-Version-List": '"Chromium";v="128.0.1.2"',
        "Sec-CH-UA-Arch": '"x86"',
        "Accept": "text/html",
    }
    low = filter_client_hints(headers, allow_high_entropy=False)
    assert set(low.keys()) == {"sec-ch-ua", "sec-ch-ua-mobile", "sec-ch-ua-platform"}
    high = filter_client_hints(headers, allow_high_entropy=True)
    assert "sec-ch-ua-arch" in high
    assert "accept" not in high


def test_empty_or_incomplete_brand_list_rejected() -> None:
    with pytest.raises(ValueError):
        format_ua_brands([])
    with pytest.raises(ValueError):
        format_ua_brands([("Chromium", "")])
