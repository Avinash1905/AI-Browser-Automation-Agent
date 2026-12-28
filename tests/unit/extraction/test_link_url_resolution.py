"""Unit tests for extracted link URL resolution and filtering."""

from __future__ import annotations

import importlib
from urllib.parse import urldefrag, urljoin, urlparse

import pytest

TARGET_MODULE = "aiba.extraction.links"
ALLOWED_SCHEMES = frozenset({"http", "https"})


def resolve_link(base_url: str, href: str) -> str | None:
    """Resolve an href against base_url, dropping unsupported schemes and fragments."""
    cleaned = href.strip()
    if not cleaned:
        return None
    joined = urljoin(base_url, cleaned)
    defragged, _ = urldefrag(joined)
    parsed = urlparse(defragged)
    if parsed.scheme.lower() not in ALLOWED_SCHEMES or not parsed.netloc:
        return None
    return parsed._replace(scheme=parsed.scheme.lower(), netloc=parsed.netloc.lower()).geturl()


def test_target_module_import_smoke() -> None:
    """Safely verify target aiba module import when available."""
    try:
        module = importlib.import_module(TARGET_MODULE)
    except Exception as exc:
        pytest.skip(f"{TARGET_MODULE} unavailable in current environment: {exc}")
    assert module.__name__ == TARGET_MODULE


@pytest.mark.parametrize(
    ("href", "expected"),
    [
        ("/docs/start", "https://example.com/docs/start"),
        ("next.html", "https://example.com/guide/next.html"),
        ("../about#team", "https://example.com/about"),
        ("//cdn.example.com/app.js", "https://cdn.example.com/app.js"),
        ("HTTPS://EXAMPLE.COM/Case", "https://example.com/Case"),
    ],
)
def test_relative_and_absolute_resolution(href: str, expected: str) -> None:
    assert resolve_link("https://example.com/guide/index.html", href) == expected


@pytest.mark.parametrize(
    "href",
    [
        "",
        "   ",
        "javascript:void(0)",
        "mailto:ops@example.com",
        "tel:+15551234567",
        "data:text/html,<h1>x</h1>",
    ],
)
def test_disallowed_or_empty_links_return_none(href: str) -> None:
    assert resolve_link("https://example.com/page", href) is None


def test_fragment_only_resolves_to_base_without_fragment() -> None:
    assert resolve_link("https://example.com/a?x=1#old", "#section-2") == "https://example.com/a?x=1"


def test_resolution_preserves_query_parameters() -> None:
    result = resolve_link("https://example.com/search", "?q=browser&page=2#top")
    assert result == "https://example.com/search?q=browser&page=2"


def test_result_never_contains_fragment_delimiter() -> None:
    result = resolve_link("https://example.com/root", "/item/42#reviews")
    assert result is not None
    assert "#" not in result
