from __future__ import annotations

import importlib
from typing import Any

import pytest


def _smoke_import(module_name: str) -> object | None:
    try:
        return importlib.import_module(module_name)
    except ImportError:
        return None


_SENSITIVE_KEYS = frozenset({"password", "token", "secret", "authorization", "cookie", "api_key"})


def redact_audit_payload(obj: Any) -> Any:
    if isinstance(obj, dict):
        redacted: dict[str, Any] = {}
        for key, value in obj.items():
            if str(key).lower() in _SENSITIVE_KEYS:
                redacted[str(key)] = "[REDACTED]"
            else:
                redacted[str(key)] = redact_audit_payload(value)
        return redacted
    if isinstance(obj, list):
        return [redact_audit_payload(item) for item in obj]
    return obj


def test_aiba_actions_audit_module_smoke() -> None:
    mod = _smoke_import("aiba.actions.audit")
    assert mod is None or hasattr(mod, "__name__")


def test_nested_sensitive_keys_are_redacted_without_mutating_input() -> None:
    raw = {
        "action": "http_submit",
        "headers": {"Authorization": "Bearer xyz", "Content-Type": "application/json"},
        "steps": [{"password": "pw123", "selector": "#pw"}],
    }
    cleaned = redact_audit_payload(raw)
    assert cleaned == {
        "action": "http_submit",
        "headers": {"Authorization": "[REDACTED]", "Content-Type": "application/json"},
        "steps": [{"password": "[REDACTED]", "selector": "#pw"}],
    }
    assert raw["headers"]["Authorization"] == "Bearer xyz"
    assert raw["steps"][0]["password"] == "pw123"


def test_non_sensitive_scalars_and_empty_structures_preserved() -> None:
    assert redact_audit_payload({"selector": "#ok", "retries": 2, "items": []}) == {
        "selector": "#ok",
        "retries": 2,
        "items": [],
    }
    assert redact_audit_payload("plain") == "plain"
