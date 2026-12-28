"""Structured logging and contextvars-based correlation ID support."""

from __future__ import annotations

import contextvars
import json
import logging
import re
import sys
import uuid
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, TextIO

_CORRELATION_ID: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "aiba_correlation_id",
    default=None,
)
_LOG_CONTEXT: contextvars.ContextVar[dict[str, Any]] = contextvars.ContextVar(
    "aiba_log_context",
    default={},
)

_RESERVED_RECORD_FIELDS = frozenset(
    {
        "name",
        "msg",
        "args",
        "levelname",
        "levelno",
        "pathname",
        "filename",
        "module",
        "exc_info",
        "exc_text",
        "stack_info",
        "lineno",
        "funcName",
        "created",
        "msecs",
        "relativeCreated",
        "thread",
        "threadName",
        "processName",
        "process",
        "message",
        "correlation_id",
        "context",
    }
)

_DEFAULT_SENSITIVE_KEYS = frozenset(
    {"password", "passwd", "secret", "token", "api_key", "apikey", "authorization", "cookie"}
)
_BEARER_PATTERN = re.compile(r"(Bearer\s+)[A-Za-z0-9._\-]+", re.IGNORECASE)


def get_correlation_id() -> str | None:
    """Return the active correlation ID for the current execution context."""
    return _CORRELATION_ID.get()


def get_log_context() -> dict[str, Any]:
    """Return a shallow copy of the current structured logging context."""
    return dict(_LOG_CONTEXT.get())


def new_correlation_id(prefix: str = "req") -> str:
    """Generate a compact correlation identifier."""
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


@contextmanager
def correlation_context(
    correlation_id: str | None = None,
    **fields: Any,
) -> Iterator[str]:
    """Bind a correlation ID and extra structured fields for the current block."""
    cid = correlation_id or get_correlation_id() or new_correlation_id()
    merged = dict(_LOG_CONTEXT.get())
    merged.update(fields)
    cid_token = _CORRELATION_ID.set(cid)
    ctx_token = _LOG_CONTEXT.set(merged)
    try:
        yield cid
    finally:
        _CORRELATION_ID.reset(cid_token)
        _LOG_CONTEXT.reset(ctx_token)


@dataclass(slots=True)
class RedactionPolicy:
    """Policy controlling redaction of secrets inside structured log fields."""

    sensitive_keys: frozenset[str] = field(default_factory=lambda: _DEFAULT_SENSITIVE_KEYS)
    replacement: str = "***REDACTED***"

    def scrub(self, value: Any, key: str | None = None) -> Any:
        """Recursively redact sensitive keys and bearer tokens."""
        if key is not None and key.lower() in self.sensitive_keys:
            return self.replacement
        if isinstance(value, Mapping):
            return {str(k): self.scrub(v, str(k)) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [self.scrub(item) for item in value]
        if isinstance(value, str):
            return _BEARER_PATTERN.sub(rf"\1{self.replacement}", value)
        return value


class CorrelationFilter(logging.Filter):
    """Attach correlation ID and context fields to every emitted ``LogRecord``."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.correlation_id = get_correlation_id() or "-"  # type: ignore[attr-defined]
        record.context = get_log_context()  # type: ignore[attr-defined]
        return True


def _extract_extras(record: logging.LogRecord) -> dict[str, Any]:
    extras: dict[str, Any] = {}
    bound_context = getattr(record, "context", None)
    if isinstance(bound_context, Mapping):
        extras.update(bound_context)
    for key, value in record.__dict__.items():
        if key not in _RESERVED_RECORD_FIELDS and not key.startswith("_"):
            extras[key] = value
    return extras


class JsonFormatter(logging.Formatter):
    """Emit structured single-line JSON log records."""

    def __init__(self, redaction: RedactionPolicy | None = None) -> None:
        super().__init__()
        self.redaction = redaction or RedactionPolicy()

    def format(self, record: logging.LogRecord) -> str:
        timestamp = datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat()
        payload: dict[str, Any] = {
            "timestamp": timestamp,
            "level": record.levelname,
            "logger": record.name,
            "message": self.redaction.scrub(record.getMessage()),
            "correlation_id": getattr(record, "correlation_id", "-"),
        }
        extras = _extract_extras(record)
        if extras:
            payload["fields"] = self.redaction.scrub(extras)
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str, ensure_ascii=False)


class KeyValueFormatter(logging.Formatter):
    """Emit compact human-readable key-value log lines."""

    def __init__(self, redaction: RedactionPolicy | None = None) -> None:
        super().__init__()
        self.redaction = redaction or RedactionPolicy()

    def format(self, record: logging.LogRecord) -> str:
        timestamp = datetime.fromtimestamp(record.created, tz=timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%S.%fZ"
        )
        cid = getattr(record, "correlation_id", "-")
        message = self.redaction.scrub(record.getMessage())
        parts = [f"{timestamp} {record.levelname:<8} [{cid}] {record.name}: {message}"]
        extras = self.redaction.scrub(_extract_extras(record))
        if isinstance(extras, dict) and extras:
            kv = " ".join(f"{k}={v!r}" for k, v in sorted(extras.items()))
            parts.append(f"| {kv}")
        output = " ".join(parts)
        if record.exc_info:
            output = f"{output}\n{self.formatException(record.exc_info)}"
        return output


class ContextLoggerAdapter(logging.LoggerAdapter[logging.Logger]):
    """Logger adapter that forwards structured fields via ``extra``."""

    def process(self, msg: Any, kwargs: Any) -> tuple[Any, Any]:
        extra = dict(self.extra) if self.extra else {}
        if "extra" in kwargs and isinstance(kwargs["extra"], Mapping):
            extra.update(kwargs["extra"])
        kwargs["extra"] = extra
        return msg, kwargs


def configure_logging(
    *,
    level: str = "INFO",
    json_format: bool = False,
    stream: TextIO | None = None,
    logger_name: str = "aiba",
    redaction: RedactionPolicy | None = None,
) -> logging.Logger:
    """Configure and return the root package logger with correlation support."""
    logger = logging.getLogger(logger_name)
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    logger.propagate = False
    logger.handlers.clear()

    handler = logging.StreamHandler(stream or sys.stderr)
    handler.addFilter(CorrelationFilter())
    handler.setFormatter(
        JsonFormatter(redaction=redaction) if json_format else KeyValueFormatter(redaction=redaction)
    )
    logger.addHandler(handler)
    return logger


def get_logger(name: str, **default_fields: Any) -> ContextLoggerAdapter:
    """Return a ``ContextLoggerAdapter`` namespaced under ``aiba``."""
    full_name = name if name.startswith("aiba") else f"aiba.{name}"
    return ContextLoggerAdapter(logging.getLogger(full_name), default_fields)
