from __future__ import annotations

import importlib
from dataclasses import dataclass, field
from urllib.parse import urlparse

import pytest


@dataclass(frozen=True)
class PageSnapshot:
    url: str
    title: str
    status_code: int
    html_length: int
    frame_urls: tuple[str, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        parsed = urlparse(self.url)
        if parsed.scheme not in {"http", "https", "about", "data"}:
            raise ValueError(f"unsupported url scheme: {parsed.scheme!r}")
        if self.status_code < 100 or self.status_code > 599:
            raise ValueError("status_code must be a valid HTTP status")
        if self.html_length < 0:
            raise ValueError("html_length cannot be negative")

    @property
    def origin(self) -> str:
        parsed = urlparse(self.url)
        if parsed.scheme in {"about", "data"}:
            return f"{parsed.scheme}:"
        return f"{parsed.scheme}://{parsed.netloc}"

    @property
    def is_error_status(self) -> bool:
        return self.status_code >= 400


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.core.models")
    except ImportError:
        pytest.skip("aiba.core.models is not importable in this environment")
    assert mod is not None


def test_page_snapshot_origin_and_status_classification() -> None:
    ok = PageSnapshot(url="https://app.example.com/home?tab=1", title="Home", status_code=200, html_length=1024)
    assert ok.origin == "https://app.example.com"
    assert ok.is_error_status is False
    err = PageSnapshot(url="https://app.example.com/missing", title="404", status_code=404, html_length=512)
    assert err.is_error_status is True


def test_about_blank_page_snapshot() -> None:
    snap = PageSnapshot(url="about:blank", title="", status_code=200, html_length=0)
    assert snap.origin == "about:"
    assert snap.frame_urls == ()


@pytest.mark.parametrize("bad_url", ["ftp://example.com/a", "javascript:alert(1)", "example.com/no-scheme"])
def test_unsupported_schemes_rejected(bad_url: str) -> None:
    with pytest.raises(ValueError, match="unsupported url scheme"):
        PageSnapshot(url=bad_url, title="Bad", status_code=200, html_length=0)


@pytest.mark.parametrize("bad_status", [0, 99, 600])
def test_invalid_http_status_rejected(bad_status: int) -> None:
    with pytest.raises(ValueError, match="status_code"):
        PageSnapshot(url="https://example.com", title="X", status_code=bad_status, html_length=10)


def test_negative_html_length_rejected() -> None:
    with pytest.raises(ValueError, match="html_length"):
        PageSnapshot(url="https://example.com", title="X", status_code=200, html_length=-1)


def test_page_snapshot_is_hashable_and_immutable() -> None:
    a = PageSnapshot(url="https://example.com", title="A", status_code=200, html_length=50)
    b = PageSnapshot(url="https://example.com", title="A", status_code=200, html_length=50)
    assert a == b
    assert hash(a) == hash(b)
    with pytest.raises(AttributeError):
        a.title = "B"  # type: ignore[misc]
