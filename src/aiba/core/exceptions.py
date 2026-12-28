"""Structured exception hierarchy for the AI Browser Automation Agent."""

from __future__ import annotations

from collections.abc import Mapping
from enum import Enum
from typing import Any


class ErrorCode(str, Enum):
    """Stable machine-readable error codes emitted by ``aiba``."""

    INTERNAL = "AIBA_INTERNAL"
    CONFIGURATION = "AIBA_CONFIGURATION"
    VALIDATION = "AIBA_VALIDATION"
    BROWSER = "AIBA_BROWSER"
    NAVIGATION = "AIBA_NAVIGATION"
    TIMEOUT = "AIBA_TIMEOUT"
    DOM_PARSE = "AIBA_DOM_PARSE"
    ELEMENT_NOT_FOUND = "AIBA_ELEMENT_NOT_FOUND"
    ELEMENT_NOT_INTERACTABLE = "AIBA_ELEMENT_NOT_INTERACTABLE"
    SELECTOR_INVALID = "AIBA_SELECTOR_INVALID"
    SELF_HEAL_FAILED = "AIBA_SELF_HEAL_FAILED"
    FRAME_NOT_FOUND = "AIBA_FRAME_NOT_FOUND"
    ACTION_FAILED = "AIBA_ACTION_FAILED"
    PLUGIN_ERROR = "AIBA_PLUGIN_ERROR"
    CIRCUIT_OPEN = "AIBA_CIRCUIT_OPEN"
    RETRY_EXHAUSTED = "AIBA_RETRY_EXHAUSTED"
    CACHE_ERROR = "AIBA_CACHE_ERROR"
    TOKEN_BUDGET_EXCEEDED = "AIBA_TOKEN_BUDGET_EXCEEDED"


class AibaError(Exception):
    """Base exception for all structured ``aiba`` failures."""

    default_code: ErrorCode = ErrorCode.INTERNAL
    default_retryable: bool = False

    def __init__(
        self,
        message: str,
        *,
        code: ErrorCode | None = None,
        retryable: bool | None = None,
        context: Mapping[str, Any] | None = None,
        cause: BaseException | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code if code is not None else self.default_code
        self.retryable = self.default_retryable if retryable is None else retryable
        self.context: dict[str, Any] = dict(context) if context else {}
        if cause is not None:
            self.__cause__ = cause

    def to_dict(self) -> dict[str, Any]:
        """Serialize the exception into a structured payload for logs or APIs."""
        payload: dict[str, Any] = {
            "type": type(self).__name__,
            "code": self.code.value,
            "message": self.message,
            "retryable": self.retryable,
            "context": dict(self.context),
        }
        if self.__cause__ is not None:
            payload["cause"] = f"{type(self.__cause__).__name__}: {self.__cause__}"
        return payload

    def with_context(self, **extra: Any) -> AibaError:
        """Merge additional diagnostic key-value pairs into ``context``."""
        self.context.update(extra)
        return self

    def __str__(self) -> str:
        base = f"[{self.code.value}] {self.message}"
        if not self.context:
            return base
        details = ", ".join(f"{key}={value!r}" for key, value in sorted(self.context.items()))
        return f"{base} ({details})"


class ConfigurationError(AibaError):
    """Raised when configuration values are invalid or missing."""

    default_code = ErrorCode.CONFIGURATION


class ValidationError(AibaError):
    """Raised when domain inputs fail validation constraints."""

    default_code = ErrorCode.VALIDATION


class BrowserError(AibaError):
    """Base error for browser lifecycle and interaction failures."""

    default_code = ErrorCode.BROWSER


class NavigationError(BrowserError):
    """Raised when navigating to a URL fails or is disallowed."""

    default_code = ErrorCode.NAVIGATION
    default_retryable = True


class TimeoutError(BrowserError):
    """Raised when an operation exceeds its allocated timeout."""

    default_code = ErrorCode.TIMEOUT
    default_retryable = True


class DomError(AibaError):
    """Base error for DOM parsing, querying, and diffing failures."""

    default_code = ErrorCode.DOM_PARSE


class DomParseError(DomError):
    """Raised when HTML or snapshot markup cannot be parsed cleanly."""

    default_code = ErrorCode.DOM_PARSE


class ElementNotFoundError(DomError):
    """Raised when no DOM node matches a requested locator."""

    default_code = ErrorCode.ELEMENT_NOT_FOUND
    default_retryable = True


class ElementNotInteractableError(DomError):
    """Raised when a located element is hidden, disabled, or obstructed."""

    default_code = ErrorCode.ELEMENT_NOT_INTERACTABLE
    default_retryable = True


class SelectorError(DomError):
    """Raised when a CSS or XPath selector expression is malformed."""

    default_code = ErrorCode.SELECTOR_INVALID


class SelfHealError(DomError):
    """Raised when self-healing locator resolution cannot meet threshold."""

    default_code = ErrorCode.SELF_HEAL_FAILED


class FrameNotFoundError(DomError):
    """Raised when an iframe or shadow root target cannot be resolved."""

    default_code = ErrorCode.FRAME_NOT_FOUND
    default_retryable = True


class ActionError(AibaError):
    """Raised when an automation action fails during execution."""

    default_code = ErrorCode.ACTION_FAILED
    default_retryable = True


class PluginError(AibaError):
    """Raised on plugin registration, lookup, or dependency resolution errors."""

    default_code = ErrorCode.PLUGIN_ERROR


class CircuitOpenError(AibaError):
    """Raised when a call is rejected because a circuit breaker is open."""

    default_code = ErrorCode.CIRCUIT_OPEN
    default_retryable = True


class RetryExhaustedError(AibaError):
    """Raised when an operation fails after consuming all retry attempts."""

    default_code = ErrorCode.RETRY_EXHAUSTED
    default_retryable = False

    def __init__(
        self,
        message: str,
        *,
        attempts: int,
        last_error: BaseException | None = None,
        context: Mapping[str, Any] | None = None,
    ) -> None:
        merged = dict(context) if context else {}
        merged["attempts"] = attempts
        super().__init__(
            message,
            code=ErrorCode.RETRY_EXHAUSTED,
            retryable=False,
            context=merged,
            cause=last_error,
        )
        self.attempts = attempts
        self.last_error = last_error


class CacheError(AibaError):
    """Raised on cache serialization or invalid cache operations."""

    default_code = ErrorCode.CACHE_ERROR


class TokenBudgetError(AibaError):
    """Raised when serialized DOM output cannot fit within a strict budget."""

    default_code = ErrorCode.TOKEN_BUDGET_EXCEEDED


def is_retryable_error(error: BaseException) -> bool:
    """Return whether ``error`` should be considered transient and retryable."""
    if isinstance(error, AibaError):
        return error.retryable
    return isinstance(error, (ConnectionError, OSError))


def wrap_exception(
    error: BaseException,
    message: str,
    *,
    wrapper: type[AibaError] = AibaError,
    context: Mapping[str, Any] | None = None,
) -> AibaError:
    """Wrap an arbitrary exception inside an ``AibaError`` subclass."""
    if isinstance(error, wrapper):
        if context:
            error.with_context(**context)
        return error
    return wrapper(message, context=context, cause=error)
