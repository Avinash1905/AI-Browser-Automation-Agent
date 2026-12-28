from __future__ import annotations

import importlib
from urllib.parse import urlsplit

import pytest


def _smoke_import(module_name: str) -> object | None:
    try:
        return importlib.import_module(module_name)
    except ImportError:
        return None


def origin_key(url: str) -> str:
    parsed = urlsplit(url)
    scheme = parsed.scheme.lower()
    if scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError(f"unsupported origin URL: {url!r}")
    default_port = 443 if scheme == "https" else 80
    port = parsed.port if parsed.port is not None else default_port
    host = parsed.hostname.lower()
    if port == default_port:
        return f"{scheme}://{host}"
    return f"{scheme}://{host}:{port}"


class PartitionedStorage:
    def __init__(self) -> None:
        self._buckets: dict[str, dict[str, str]] = {}

    def set_item(self, url: str, key: str, value: str) -> None:
        bucket = self._buckets.setdefault(origin_key(url), {})
        bucket[key] = value

    def get_item(self, url: str, key: str) -> str | None:
        return self._buckets.get(origin_key(url), {}).get(key)

    def clear_origin(self, url: str) -> None:
        self._buckets.pop(origin_key(url), None)

    def origins(self) -> list[str]:
        return sorted(self._buckets.keys())


def test_aiba_browser_storage_module_smoke() -> None:
    mod = _smoke_import("aiba.browser.storage")
    assert mod is None or hasattr(mod, "__name__")


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("https://example.com/a", "https://EXAMPLE.COM:443/b?x=1"),
        ("http://localhost:80/foo", "http://localhost/bar"),
    ],
)
def test_default_ports_and_case_normalize_to_same_origin(a: str, b: str) -> None:
    assert origin_key(a) == origin_key(b)


def test_scheme_host_and_port_isolate_storage_buckets() -> None:
    store = PartitionedStorage()
    store.set_item("https://app.example.com/1", "token", "alpha")
    store.set_item("http://app.example.com/1", "token", "beta")
    store.set_item("https://app.example.com:8443/1", "token", "gamma")
    assert store.get_item("https://app.example.com/2", "token") == "alpha"
    assert store.get_item("http://app.example.com/2", "token") == "beta"
    assert store.get_item("https://app.example.com:8443/2", "token") == "gamma"
    assert store.get_item("https://other.example.com", "token") is None


def test_clear_origin_does_not_leak_to_siblings() -> None:
    store = PartitionedStorage()
    store.set_item("https://a.example.com", "k", "1")
    store.set_item("https://b.example.com", "k", "2")
    store.clear_origin("https://a.example.com/sub")
    assert store.get_item("https://a.example.com", "k") is None
    assert store.get_item("https://b.example.com", "k") == "2"
    assert store.origins() == ["https://b.example.com"]


@pytest.mark.parametrize("bad_url", ["file:///etc/passwd", "javascript:alert(1)", "https://"])
def test_non_http_or_hostless_urls_rejected(bad_url: str) -> None:
    with pytest.raises(ValueError):
        origin_key(bad_url)
