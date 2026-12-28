from __future__ import annotations

import importlib
from urllib.parse import urlparse

import pytest

ALLOWED_SCHEMES = frozenset({"http", "https"})
MAX_PAYLOAD_BYTES = 64 * 1024
MIN_TIMEOUT_S = 1.0
MAX_TIMEOUT_S = 120.0


def _validate_run_request(url: str, payload_bytes: int, timeout_s: float) -> float:
    parsed = urlparse(url)
    if parsed.scheme not in ALLOWED_SCHEMES or not parsed.netloc:
        raise ValueError(f"disallowed or invalid target url: {url}")
    if payload_bytes < 0 or payload_bytes > MAX_PAYLOAD_BYTES:
        raise ValueError("payload size exceeds limit")
    if timeout_s <= 0:
        raise ValueError("timeout_s must be positive")
    return max(MIN_TIMEOUT_S, min(MAX_TIMEOUT_S, timeout_s))


def test_aiba_api_validation_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.api.validation")
    except ImportError:
        pytest.skip("aiba.api.validation is not installed in this environment")
    assert mod is not None


def test_valid_https_url_and_clamped_timeout() -> None:
    assert _validate_run_request("https://example.com/login", 512, 30.0) == 30.0
    assert _validate_run_request("http://localhost:8000", 128, 0.2) == MIN_TIMEOUT_S
    assert _validate_run_request("https://example.com", 128, 999.0) == MAX_TIMEOUT_S


def test_disallowed_schemes_are_rejected() -> None:
    for bad in ("file:///etc/passwd", "javascript:alert(1)", "ftp://example.com/a", "example.com"):
        with pytest.raises(ValueError, match="target url"):
            _validate_run_request(bad, 64, 10.0)


def test_oversized_or_negative_payload_is_rejected() -> None:
    with pytest.raises(ValueError, match="payload size"):
        _validate_run_request("https://example.com", MAX_PAYLOAD_BYTES + 1, 10.0)
    with pytest.raises(ValueError, match="payload size"):
        _validate_run_request("https://example.com", -1, 10.0)


def test_non_positive_timeout_is_rejected() -> None:
    with pytest.raises(ValueError, match="timeout_s"):
        _validate_run_request("https://example.com", 16, 0.0)
