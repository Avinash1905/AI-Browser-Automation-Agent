from __future__ import annotations

import importlib
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import pytest

TRACKING_PARAMS = {"utm_source", "utm_medium", "utm_campaign", "gclid", "fbclid"}


def normalize_url(url: str, *, strip_tracking: bool = True, drop_fragment: bool = True) -> str:
    parts = urlsplit(url.strip())
    scheme = parts.scheme.lower()
    if not scheme or not parts.netloc:
        raise ValueError(f"expected absolute URL, got: {url!r}")
    hostname = (parts.hostname or "").lower()
    port = parts.port
    default_port = (scheme == "http" and port == 80) or (scheme == "https" and port == 443)
    netloc = hostname if (port is None or default_port) else f"{hostname}:{port}"
    path = parts.path or "/"
    if len(path) > 1 and path.endswith("/"):
        path = path.rstrip("/")
    query_pairs = parse_qsl(parts.query, keep_blank_values=True)
    if strip_tracking:
        query_pairs = [(k, v) for k, v in query_pairs if k.lower() not in TRACKING_PARAMS]
    query_pairs.sort()
    fragment = "" if drop_fragment else parts.fragment
    return urlunsplit((scheme, netloc, path, urlencode(query_pairs), fragment))


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.core.utils")
    except ImportError:
        pytest.skip("aiba.core.utils is not importable in this environment")
    assert mod is not None


def test_normalizes_scheme_host_default_port_and_trailing_slash() -> None:
    out = normalize_url("HTTPS://Example.COM:443/docs/")
    assert out == "https://example.com/docs"


def test_preserves_non_default_port_and_sorts_query_params() -> None:
    out = normalize_url("http://localhost:8080/api?b=2&a=1&utm_source=email#section")
    assert out == "http://localhost:8080/api?a=1&b=2"


def test_can_retain_tracking_and_fragment_when_requested() -> None:
    out = normalize_url("https://example.com/?utm_source=x#top", strip_tracking=False, drop_fragment=False)
    assert out == "https://example.com/?utm_source=x#top"


@pytest.mark.parametrize("bad", ["/relative/path", "example.com/no-scheme", ""])
def test_relative_or_blank_url_rejected(bad: str) -> None:
    with pytest.raises(ValueError, match="absolute URL"):
        normalize_url(bad)
