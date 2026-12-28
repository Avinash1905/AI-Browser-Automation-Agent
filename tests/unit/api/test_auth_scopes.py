from __future__ import annotations

import hmac
import importlib

import pytest


def _has_required_scopes(granted: set[str], required: set[str], expires_at: float, now: float) -> bool:
    if now >= expires_at:
        return False
    if "*" in granted:
        return False  # Explicit policy: disallow unconstrained wildcard tokens.
    return required.issubset(granted)


def _verify_bearer(expected_token: str, provided_token: str) -> bool:
    if not expected_token or not provided_token:
        return False
    return hmac.compare_digest(expected_token.encode("utf-8"), provided_token.encode("utf-8"))


def test_aiba_api_auth_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.api.auth")
    except ImportError:
        pytest.skip("aiba.api.auth is not installed in this environment")
    assert mod is not None


def test_least_privilege_scope_check_passes_when_covered() -> None:
    granted = {"runs:read", "runs:write", "traces:read"}
    assert _has_required_scopes(granted, {"runs:read", "traces:read"}, expires_at=100.0, now=50.0)


def test_missing_scope_is_denied() -> None:
    granted = {"runs:read"}
    assert not _has_required_scopes(granted, {"runs:write"}, expires_at=100.0, now=50.0)


def test_wildcard_scope_is_explicitly_denied() -> None:
    assert not _has_required_scopes({"*"}, {"runs:read"}, expires_at=100.0, now=10.0)


def test_expired_token_is_denied_at_boundary() -> None:
    assert not _has_required_scopes({"runs:read"}, {"runs:read"}, expires_at=100.0, now=100.0)


def test_constant_time_bearer_comparison() -> None:
    assert _verify_bearer("tok_live_abc", "tok_live_abc")
    assert not _verify_bearer("tok_live_abc", "tok_live_abd")
    assert not _verify_bearer("tok_live_abc", "")
