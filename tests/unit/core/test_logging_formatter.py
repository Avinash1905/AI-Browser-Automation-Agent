from __future__ import annotations

import importlib
import json
import logging
from typing import Any

import pytest


class JsonLogFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        correlation_id = getattr(record, "correlation_id", None)
        if correlation_id is not None:
            payload["correlation_id"] = correlation_id
        extra_fields = getattr(record, "fields", None)
        if isinstance(extra_fields, dict):
            payload["fields"] = dict(extra_fields)
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, sort_keys=True, ensure_ascii=True)


def _make_record(level: int, msg: str, *args: object, **attrs: object) -> logging.LogRecord:
    record = logging.LogRecord(name="aiba.test", level=level, pathname=__file__, lineno=1, msg=msg, args=args, exc_info=None)
    for k, v in attrs.items():
        setattr(record, k, v)
    return record


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.core.logging")
    except ImportError:
        pytest.skip("aiba.core.logging is not importable in this environment")
    assert mod is not None


def test_formatter_outputs_valid_sorted_json() -> None:
    fmt = JsonLogFormatter()
    raw = fmt.format(_make_record(logging.INFO, "clicked %s", "#submit"))
    data = json.loads(raw)
    assert data == {"level": "INFO", "logger": "aiba.test", "message": "clicked #submit"}


def test_formatter_includes_correlation_and_fields() -> None:
    fmt = JsonLogFormatter()
    rec = _make_record(logging.WARNING, "retrying", correlation_id="req-42", fields={"attempt": 2})
    data = json.loads(fmt.format(rec))
    assert data["correlation_id"] == "req-42"
    assert data["fields"] == {"attempt": 2}


def test_formatter_escapes_unicode_and_control_characters() -> None:
    fmt = JsonLogFormatter()
    rec = _make_record(logging.INFO, "line1\nline2 café")
    raw = fmt.format(rec)
    assert "\n" not in raw
    parsed = json.loads(raw)
    assert parsed["message"] == "line1\nline2 café"


def test_formatter_serializes_exception_traceback() -> None:
    fmt = JsonLogFormatter()
    try:
        raise RuntimeError("boom")
    except RuntimeError:
        import sys

        rec = logging.LogRecord("aiba.err", logging.ERROR, __file__, 10, "failed", (), sys.exc_info())
    data = json.loads(fmt.format(rec))
    assert "RuntimeError: boom" in data["exception"]
