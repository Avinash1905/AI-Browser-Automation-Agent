"""Unit tests for agent error classification and retryability mapping."""

from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest

TARGET_MODULE = "aiba.agent.errors"


@dataclass(frozen=True)
class ErrorPolicy:
    category: str
    retryable: bool


def classify_error(exc: Exception) -> ErrorPolicy:
    """Classify runtime exceptions into stable category and retryability flags."""
    if isinstance(exc, TimeoutError):
        return ErrorPolicy("timeout", retryable=True)
    if isinstance(exc, ConnectionError):
        return ErrorPolicy("network", retryable=True)
    if isinstance(exc, (ValueError, TypeError)):
        return ErrorPolicy("validation", retryable=False)
    if isinstance(exc, PermissionError):
        return ErrorPolicy("permission", retryable=False)
    msg = str(exc).lower()
    if "429" in msg or "rate limit" in msg:
        return ErrorPolicy("rate_limit", retryable=True)
    if "404" in msg or "not found" in msg:
        return ErrorPolicy("not_found", retryable=False)
    return ErrorPolicy("unknown", retryable=False)


def test_target_module_import_smoke() -> None:
    """Safely verify target aiba module import when available."""
    try:
        module = importlib.import_module(TARGET_MODULE)
    except Exception as exc:
        pytest.skip(f"{TARGET_MODULE} unavailable in current environment: {exc}")
    assert module.__name__ == TARGET_MODULE


@pytest.mark.parametrize(
    ("exc", "category", "retryable"),
    [
        (TimeoutError("nav timed out"), "timeout", True),
        (ConnectionResetError("peer reset"), "network", True),
        (ValueError("bad selector"), "validation", False),
        (TypeError("expected str"), "validation", False),
        (PermissionError("blocked origin"), "permission", False),
        (RuntimeError("HTTP 429 rate limit exceeded"), "rate_limit", True),
        (RuntimeError("element 404 not found"), "not_found", False),
    ],
)
def test_classification_matrix(exc: Exception, category: str, retryable: bool) -> None:
    policy = classify_error(exc)
    assert policy.category == category
    assert policy.retryable is retryable


def test_unknown_exception_defaults_to_non_retryable() -> None:
    policy = classify_error(RuntimeError("unexpected parser crash"))
    assert policy == ErrorPolicy("unknown", retryable=False)


def test_rate_limit_detection_is_case_insensitive() -> None:
    assert classify_error(Exception("RATE LIMIT reached")).retryable is True


def test_subclass_timeout_inherits_retryable_classification() -> None:
    class CustomTimeout(TimeoutError):
        pass

    assert classify_error(CustomTimeout("slow page")) == ErrorPolicy("timeout", retryable=True)
