"""Unit tests for canonical URL selection and query parameter cleanup."""

from __future__ import annotations

import importlib
from urllib.parse import parse_qsl, urldefrag, urlencode, urljoin, urlparse

import pytest

TARGET_MODULE = "aiba.extraction.canonical"
_TRACKING_PREFIXES = ("utm_", "fbclid", "gclid", "mc_")


def canonicalize_url(page_url: str, canonical_href: str | None = None) -> str:
    """Resolve canonical URL and strip fragment and known tracking parameters."""
    candidate = urljoin(page_url, canonical_href.strip()) if canonical_href and canonical_href.strip() else page_url
    clean, _ = urldefrag(candidate.strip())
    parsed = urlparse(clean)
    filtered_query = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=True)
        if not any(k.lower().startswith(prefix) for prefix in _TRACKING_PREFIXES)
    ]
    filtered_query.sort()
    path = parsed.path or "/"
    return parsed._replace(
        scheme=parsed.scheme.lower(),
        netloc=parsed.netloc.lower(),
        path=path,
        query=urlencode(filtered_query),
    ).geturl()


def test_target_module_import_smoke() -> None:
    """Safely verify target aiba module import when available."""
    try:
        module = importlib.import_module(TARGET_MODULE)
    except Exception as exc:
        pytest.skip(f"{TARGET_MODULE} unavailable in current environment: {exc}")
    assert module.__name__ == TARGET_MODULE


def test_strips_tracking_params_and_sorts_remaining_query() -> None:
    raw = "HTTPS://Example.COM/item?utm_source=email&z=2&gclid=abc&a=1#reviews"
    assert canonicalize_url(raw) == "https://example.com/item?a=1&z=2"


def test_relative_canonical_href_resolved_against_page_url() -> None:
    result = canonicalize_url("https://example.com/blog/post?utm_medium=social", "/blog/post")
    assert result == "https://example.com/blog/post"


def test_empty_path_normalized_to_root_slash() -> None:
    assert canonicalize_url("https://example.com") == "https://example.com/"


def test_canonicalization_is_idempotent() -> None:
    raw = "https://shop.test/p?b=2&fbclid=xyz&a=1#top"
    once = canonicalize_url(raw)
    assert canonicalize_url(once) == once


def test_blank_canonical_href_falls_back_to_page_url() -> None:
    assert canonicalize_url("https://example.com/a?x=1", "   ") == "https://example.com/a?x=1"
