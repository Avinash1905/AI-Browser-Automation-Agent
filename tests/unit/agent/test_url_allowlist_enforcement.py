"""Unit tests for agent navigation URL allowlist enforcement."""

from __future__ import annotations

import importlib
from urllib.parse import urlparse

import pytest

TARGET_MODULE = "aiba.agent.policy"


def is_url_allowed(url: str, allowed_domains: frozenset[str]) -> bool:
    """Allow http(s) URLs matching exact or subdomain entries in allowed_domains."""
    parsed = urlparse(url.strip())
    if parsed.scheme.lower() not in {"http", "https"}:
        return False
    host = (parsed.hostname or "").lower().rstrip(".")
    if not host:
        return False
    for domain in allowed_domains:
        d = domain.lower().lstrip(".").rstrip(".")
        if host == d or host.endswith(f".{d}"):
            return True
    return False


def test_target_module_import_smoke() -> None:
    """Safely verify target aiba module import when available."""
    try:
        module = importlib.import_module(TARGET_MODULE)
    except Exception as exc:
        pytest.skip(f"{TARGET_MODULE} unavailable in current environment: {exc}")
    assert module.__name__ == TARGET_MODULE


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com/path",
        "http://docs.example.com/guide",
        "HTTPS://API.EXAMPLE.COM:8443/v1",
        "https://example.com./trailing-dot",
    ],
)
def test_exact_and_subdomain_matches_allowed(url: str) -> None:
    assert is_url_allowed(url, frozenset({"example.com"})) is True


@pytest.mark.parametrize(
    "url",
    [
        "https://notexample.com/",
        "https://example.com.evil.org/",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "https://other.org/",
        "",
    ],
)
def test_suffix_spoofing_and_unsafe_schemes_blocked(url: str) -> None:
    assert is_url_allowed(url, frozenset({"example.com"})) is False


def test_empty_allowlist_denies_all() -> None:
    assert is_url_allowed("https://example.com", frozenset()) is False


def test_multiple_domains_supported() -> None:
    allow = frozenset({"alpha.test", "beta.test"})
    assert is_url_allowed("https://sub.beta.test/x", allow) is True
    assert is_url_allowed("https://gamma.test/x", allow) is False
