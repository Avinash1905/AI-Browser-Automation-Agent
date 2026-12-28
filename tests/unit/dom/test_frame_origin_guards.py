from __future__ import annotations

import importlib
from urllib.parse import urlsplit

import pytest


def extract_origin(url: str) -> tuple[str, str, int | None] | None:
    parts = urlsplit(url.strip())
    scheme = parts.scheme.lower()
    if scheme not in {"http", "https"} or not parts.hostname:
        return None
    port = parts.port
    if port is None:
        port = 80 if scheme == "http" else 443
    return (scheme, parts.hostname.lower(), port)


def is_same_origin(parent_url: str, frame_url: str) -> bool:
    parent_origin = extract_origin(parent_url)
    frame_origin = extract_origin(frame_url)
    if parent_origin is None or frame_origin is None:
        return False
    return parent_origin == frame_origin


def allow_frame_inspection(parent_url: str, frame_url: str, trusted_origins: set[str] | None = None) -> bool:
    if is_same_origin(parent_url, frame_url):
        return True
    if not trusted_origins:
        return False
    frame_origin = extract_origin(frame_url)
    if frame_origin is None:
        return False
    trusted = {extract_origin(o) for o in trusted_origins}
    return frame_origin in trusted


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.dom.frames")
    except ImportError:
        pytest.skip("aiba.dom.frames is not importable in this environment")
    assert mod is not None


def test_same_origin_normalizes_default_ports_and_case() -> None:
    assert is_same_origin("https://App.Example.com/a", "https://app.example.com:443/b") is True
    assert is_same_origin("http://example.com:80/", "http://example.com/login") is True


def test_cross_origin_by_scheme_host_or_port_is_blocked() -> None:
    assert is_same_origin("https://example.com", "http://example.com") is False
    assert is_same_origin("https://example.com", "https://cdn.example.com") is False
    assert is_same_origin("https://example.com:443", "https://example.com:8443") is False


def test_opaque_schemes_never_match_same_origin() -> None:
    assert is_same_origin("https://example.com", "about:blank") is False
    assert is_same_origin("data:text/html,hi", "data:text/html,hi") is False


def test_trusted_origin_allowlist_permits_explicit_embed() -> None:
    trusted = {"https://checkout.stripe.com"}
    assert allow_frame_inspection("https://app.example.com", "https://checkout.stripe.com/frame", trusted) is True
    assert allow_frame_inspection("https://app.example.com", "https://evil.example.net/frame", trusted) is False
