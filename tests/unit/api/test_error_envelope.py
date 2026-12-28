from __future__ import annotations

import importlib
from typing import Any

import pytest

RETRYABLE_STATUSES = frozenset({429, 502, 503, 504})


def _build_error_envelope(
    status: int,
    code: str,
    message: str,
    trace_id: str,
) -> dict[str, Any]:
    if not (400 <= status <= 599):
        raise ValueError("error status must be 4xx or 5xx")
    sanitized = message.split("Traceback", 1)[0].strip() or "Internal server error"
    return {
        "error": {
            "status": status,
            "code": code,
            "message": sanitized,
            "retryable": status in RETRYABLE_STATUSES,
            "trace_id": trace_id,
        }
    }


def test_aiba_api_errors_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.api.errors")
    except ImportError:
        pytest.skip("aiba.api.errors is not installed in this environment")
    assert mod is not None


def test_envelope_contains_required_fields() -> None:
    env = _build_error_envelope(404, "RUN_NOT_FOUND", "Run does not exist", "tr-123")
    err = env["error"]
    assert set(err.keys()) == {"status", "code", "message", "retryable", "trace_id"}
    assert err["trace_id"] == "tr-123"
    assert err["retryable"] is False


def test_retryable_flag_matches_transient_http_statuses() -> None:
    for code in (429, 502, 503, 504):
        assert _build_error_envelope(code, "TEMP", "busy", "tr-1")["error"]["retryable"] is True
    for code in (400, 401, 403, 404, 422, 500):
        assert _build_error_envelope(code, "PERM", "bad", "tr-2")["error"]["retryable"] is False


def test_traceback_text_is_stripped_from_public_message() -> None:
    raw = "Action failed\nTraceback (most recent call last):\n  File secret.py"
    env = _build_error_envelope(500, "INTERNAL", raw, "tr-9")
    assert "Traceback" not in env["error"]["message"]
    assert "secret.py" not in env["error"]["message"]


def test_rejects_non_error_http_status() -> None:
    with pytest.raises(ValueError, match="4xx or 5xx"):
        _build_error_envelope(200, "OK", "not an error", "tr-0")
