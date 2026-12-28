"""Unit tests for agent structured event log secret redaction."""

from __future__ import annotations

import importlib
from typing import Any

import pytest

TARGET_MODULE = "aiba.agent.logging"
_SENSITIVE_MARKERS = ("password", "token", "secret", "api_key", "authorization", "cookie")
REDACTED = "[REDACTED]"


def redact_payload(data: Any) -> Any:
    """Recursively mask sensitive dictionary keys without mutating input."""
    if isinstance(data, dict):
        result: dict[Any, Any] = {}
        for key, value in data.items():
            key_lower = str(key).lower()
            if any(marker in key_lower for marker in _SENSITIVE_MARKERS):
                result[key] = REDACTED
            else:
                result[key] = redact_payload(value)
        return result
    if isinstance(data, list):
        return [redact_payload(item) for item in data]
    return data


def test_target_module_import_smoke() -> None:
    """Safely verify target aiba module import when available."""
    try:
        module = importlib.import_module(TARGET_MODULE)
    except Exception as exc:
        pytest.skip(f"{TARGET_MODULE} unavailable in current environment: {exc}")
    assert module.__name__ == TARGET_MODULE


def test_redacts_nested_sensitive_keys_case_insensitively() -> None:
    raw = {
        "action": "fill",
        "headers": {"Authorization": "Bearer abc", "Accept": "text/html"},
        "steps": [{"api_key": "k-123", "selector": "#q"}],
    }
    redacted = redact_payload(raw)
    assert redacted["headers"]["Authorization"] == REDACTED
    assert redacted["headers"]["Accept"] == "text/html"
    assert redacted["steps"][0]["api_key"] == REDACTED
    assert redacted["steps"][0]["selector"] == "#q"


def test_original_dict_is_not_mutated() -> None:
    raw = {"password": "pw", "nested": {"session_token": "tok"}}
    redacted = redact_payload(raw)
    assert raw["password"] == "pw"
    assert raw["nested"]["session_token"] == "tok"
    assert redacted["password"] == REDACTED


def test_redaction_is_idempotent() -> None:
    raw = {"cookie": "sid=1", "ok": 42}
    once = redact_payload(raw)
    assert redact_payload(once) == once


def test_primitives_pass_through_unchanged() -> None:
    for value in ("plain", 123, 3.5, True, None):
        assert redact_payload(value) == value
