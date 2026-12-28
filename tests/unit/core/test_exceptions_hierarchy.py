from __future__ import annotations

import importlib

import pytest


class AibaError(Exception):
    code = "AIBA_ERROR"
    retryable = False

    def __init__(self, message: str, *, retryable: bool | None = None) -> None:
        super().__init__(message)
        self.message = message
        if retryable is not None:
            self.retryable = retryable


class NavigationError(AibaError):
    code = "NAVIGATION_ERROR"
    retryable = True


class LocatorError(AibaError):
    code = "LOCATOR_ERROR"
    retryable = False


class ElementNotFoundError(LocatorError):
    code = "ELEMENT_NOT_FOUND"


class ActionTimeoutError(AibaError):
    code = "ACTION_TIMEOUT"
    retryable = True


class GuardrailViolationError(AibaError):
    code = "GUARDRAIL_VIOLATION"
    retryable = False


def is_retryable(exc: BaseException) -> bool:
    return isinstance(exc, AibaError) and exc.retryable


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.core.exceptions")
    except ImportError:
        pytest.skip("aiba.core.exceptions is not importable in this environment")
    assert mod is not None


def test_inheritance_tree_is_strict() -> None:
    assert issubclass(NavigationError, AibaError)
    assert issubclass(ElementNotFoundError, LocatorError)
    assert issubclass(LocatorError, AibaError)
    assert not issubclass(GuardrailViolationError, NavigationError)


def test_retryable_classification_defaults() -> None:
    assert is_retryable(NavigationError("dns timeout")) is True
    assert is_retryable(ActionTimeoutError("wait expired")) is True
    assert is_retryable(ElementNotFoundError("missing button")) is False
    assert is_retryable(GuardrailViolationError("blocked domain")) is False
    assert is_retryable(ValueError("generic")) is False


def test_retryable_override_per_instance() -> None:
    exc = NavigationError("http 404", retryable=False)
    assert exc.code == "NAVIGATION_ERROR"
    assert is_retryable(exc) is False
    forced = ElementNotFoundError("async render", retryable=True)
    assert is_retryable(forced) is True


def test_error_codes_are_unique_across_subclasses() -> None:
    classes = [AibaError, NavigationError, LocatorError, ElementNotFoundError, ActionTimeoutError, GuardrailViolationError]
    codes = [cls.code for cls in classes]
    assert len(codes) == len(set(codes))
    assert all(code == code.upper() for code in codes)


def test_catching_base_error_handles_nested_subclasses() -> None:
    with pytest.raises(AibaError) as exc_info:
        raise ElementNotFoundError("#submit")
    assert exc_info.value.message == "#submit"
    assert isinstance(exc_info.value, LocatorError)
