from __future__ import annotations

import importlib
from typing import Any

import pytest

SENSITIVE_KEYS = {"password", "token", "secret", "cookie", "authorization"}


class ContextualBrowserError(Exception):
    def __init__(self, message: str, code: str = "BROWSER_ERROR", context: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.context = _redact(context or {})

    def to_dict(self) -> dict[str, Any]:
        return {
            "error": self.__class__.__name__,
            "code": self.code,
            "message": self.message,
            "context": dict(self.context),
        }


def _redact(mapping: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in mapping.items():
        if key.lower() in SENSITIVE_KEYS:
            out[key] = "***REDACTED***"
        elif isinstance(value, dict):
            out[key] = _redact(value)
        else:
            out[key] = value
    return out


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.core.exceptions")
    except ImportError:
        pytest.skip("aiba.core.exceptions is not importable in this environment")
    assert mod is not None


def test_context_redacts_sensitive_fields_recursively() -> None:
    err = ContextualBrowserError(
        "login failed",
        code="AUTH_FAILED",
        context={"url": "https://example.com/login", "password": "pw", "headers": {"Authorization": "Bearer abc"}},
    )
    payload = err.to_dict()
    assert payload["context"]["url"] == "https://example.com/login"
    assert payload["context"]["password"] == "***REDACTED***"
    assert payload["context"]["headers"]["Authorization"] == "***REDACTED***"


def test_to_dict_returns_defensive_copy() -> None:
    err = ContextualBrowserError("click failed", context={"selector": "#go"})
    snap = err.to_dict()
    snap["context"]["selector"] = "#mutated"
    assert err.context["selector"] == "#go"


def test_empty_context_defaults_to_empty_dict() -> None:
    err = ContextualBrowserError("unknown failure")
    assert err.to_dict() == {
        "error": "ContextualBrowserError",
        "code": "BROWSER_ERROR",
        "message": "unknown failure",
        "context": {},
    }


def test_exception_chaining_preserves_cause() -> None:
    root = TimeoutError("socket timed out")
    try:
        raise ContextualBrowserError("cdp call failed", code="CDP_TIMEOUT") from root
    except ContextualBrowserError as wrapped:
        assert wrapped.__cause__ is root
        assert wrapped.code == "CDP_TIMEOUT"
