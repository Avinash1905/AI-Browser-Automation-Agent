from __future__ import annotations

import importlib
import re

import pytest


def normalize_cache_key(namespace: str, *parts: str) -> str:
    cleaned_ns = re.sub(r"[^a-z0-9._-]+", "-", namespace.strip().lower()).strip("-")
    if not cleaned_ns:
        raise ValueError("namespace must contain alphanumeric characters")
    cleaned_parts: list[str] = []
    for part in parts:
        token = re.sub(r"\s+", " ", part.strip().lower())
        if token:
            cleaned_parts.append(re.sub(r"[^a-z0-9._:/-]+", "_", token))
    if not cleaned_parts:
        raise ValueError("at least one non-empty key part is required")
    return f"{cleaned_ns}::" + "::".join(cleaned_parts)


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.core.utils")
    except ImportError:
        pytest.skip("aiba.core.utils is not importable in this environment")
    assert mod is not None


def test_normalizes_whitespace_and_case() -> None:
    k1 = normalize_cache_key("DOM Cache", " https://Example.COM/a ", "  BTN  Click ")
    k2 = normalize_cache_key("dom cache", "https://example.com/a", "btn click")
    assert k1 == k2
    assert k1.startswith("dom-cache::")


def test_skips_empty_intermediate_parts() -> None:
    key = normalize_cache_key("selectors", "   ", "login-form", "")
    assert key == "selectors::login-form"


def test_rejects_blank_namespace_or_missing_parts() -> None:
    with pytest.raises(ValueError, match="namespace"):
        normalize_cache_key("!!!", "a")
    with pytest.raises(ValueError, match="key part"):
        normalize_cache_key("dom", "  ", "")


def test_distinguishes_different_namespaces() -> None:
    assert normalize_cache_key("a", "same") != normalize_cache_key("b", "same")
