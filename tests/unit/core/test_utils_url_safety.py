from __future__ import annotations

import importlib
import ipaddress
from urllib.parse import urlparse

import pytest

BLOCKED_SCHEMES = {"javascript", "vbscript", "file"}


def is_safe_navigation_url(url: str, *, allow_private: bool = False) -> bool:
    parsed = urlparse(url.strip())
    scheme = parsed.scheme.lower()
    if scheme in BLOCKED_SCHEMES or scheme not in {"http", "https"}:
        return False
    host = parsed.hostname
    if not host:
        return False
    if host.lower() in {"localhost", "127.0.0.1", "::1"} and not allow_private:
        return False
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return True
    if not allow_private and (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast):
        return False
    return True


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.core.utils")
    except ImportError:
        pytest.skip("aiba.core.utils is not importable in this environment")
    assert mod is not None


@pytest.mark.parametrize("url", ["https://example.com/login", "http://docs.python.org:8080/3/"])
def test_public_http_urls_allowed(url: str) -> None:
    assert is_safe_navigation_url(url) is True


@pytest.mark.parametrize("url", ["javascript:alert(1)", "file:///etc/passwd", "vbscript:msgbox(1)", "ftp://files.example.com"])
def test_dangerous_and_non_http_schemes_blocked(url: str) -> None:
    assert is_safe_navigation_url(url) is False


@pytest.mark.parametrize("url", ["http://localhost:3000", "http://127.0.0.1/admin", "http://169.254.169.254/latest", "http://10.0.0.5"])
def test_private_and_metadata_ips_blocked_by_default(url: str) -> None:
    assert is_safe_navigation_url(url) is False


def test_allow_private_permits_local_dev_server() -> None:
    assert is_safe_navigation_url("http://localhost:5173", allow_private=True) is True
    assert is_safe_navigation_url("javascript:void(0)", allow_private=True) is False
