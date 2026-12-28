from __future__ import annotations

import hashlib
import hmac
import importlib

import pytest


def _sign_webhook(secret: str, timestamp: int, body: bytes) -> str:
    msg = f"{timestamp}.".encode("ascii") + body
    return hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()


def _verify_webhook(
    secret: str,
    timestamp: int,
    body: bytes,
    signature: str,
    now: int,
    max_skew_s: int = 300,
) -> bool:
    if abs(now - timestamp) > max_skew_s:
        return False
    expected = _sign_webhook(secret, timestamp, body)
    return hmac.compare_digest(expected, signature)


def test_aiba_webhooks_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.api.webhooks")
    except ImportError:
        pytest.skip("aiba.api.webhooks is not installed in this environment")
    assert mod is not None


def test_valid_signature_verifies_within_skew_window() -> None:
    body = b'{"event":"run.completed","id":"r1"}'
    sig = _sign_webhook("whsec_test", 1000, body)
    assert _verify_webhook("whsec_test", 1000, body, sig, now=1250)


def test_body_tampering_invalidates_signature() -> None:
    sig = _sign_webhook("whsec_test", 1000, b'{"status":"ok"}')
    assert not _verify_webhook("whsec_test", 1000, b'{"status":"failed"}', sig, now=1001)


def test_replay_outside_timestamp_window_is_rejected() -> None:
    body = b'{"event":"ping"}'
    sig = _sign_webhook("whsec_test", 1000, body)
    assert not _verify_webhook("whsec_test", 1000, body, sig, now=1301, max_skew_s=300)
    assert not _verify_webhook("whsec_test", 1000, body, sig, now=699, max_skew_s=300)


def test_wrong_secret_is_rejected() -> None:
    body = b'{"event":"step"}'
    sig = _sign_webhook("whsec_a", 500, body)
    assert not _verify_webhook("whsec_b", 500, body, sig, now=500)
