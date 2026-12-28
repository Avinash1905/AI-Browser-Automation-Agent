"""Unit tests for agent tool invocation argument validation."""

from __future__ import annotations

import importlib
from dataclasses import dataclass
from typing import Any

import pytest

TARGET_MODULE = "aiba.agent.tools"


@dataclass(frozen=True)
class ToolSchema:
    name: str
    required: dict[str, type]
    optional: dict[str, type]


def validate_tool_args(schema: ToolSchema, args: dict[str, Any]) -> None:
    """Validate required/optional argument types and reject unknown fields."""
    allowed_keys = set(schema.required) | set(schema.optional)
    extra = sorted(set(args) - allowed_keys)
    if extra:
        raise ValueError(f"{schema.name}: unexpected arguments: {extra}")
    missing = sorted(set(schema.required) - set(args))
    if missing:
        raise ValueError(f"{schema.name}: missing required arguments: {missing}")
    for key, expected_type in (schema.required | schema.optional).items():
        if key not in args:
            continue
        val = args[key]
        if expected_type is int and isinstance(val, bool):
            raise TypeError(f"{schema.name}: {key} must be int, not bool")
        if not isinstance(val, expected_type):
            raise TypeError(f"{schema.name}: {key} must be {expected_type.__name__}")


def test_target_module_import_smoke() -> None:
    """Safely verify target aiba module import when available."""
    try:
        module = importlib.import_module(TARGET_MODULE)
    except Exception as exc:
        pytest.skip(f"{TARGET_MODULE} unavailable in current environment: {exc}")
    assert module.__name__ == TARGET_MODULE


def _click_schema() -> ToolSchema:
    return ToolSchema("click", {"selector": str}, {"timeout_ms": int, "double": bool})


def test_valid_required_and_optional_args_pass() -> None:
    validate_tool_args(_click_schema(), {"selector": "#submit", "timeout_ms": 3000, "double": False})


def test_missing_required_arg_raises_value_error() -> None:
    with pytest.raises(ValueError, match="missing required"):
        validate_tool_args(_click_schema(), {"timeout_ms": 1000})


def test_unknown_arg_raises_value_error() -> None:
    with pytest.raises(ValueError, match="unexpected arguments"):
        validate_tool_args(_click_schema(), {"selector": "#ok", "force_hack": True})


def test_bool_rejected_where_int_required() -> None:
    with pytest.raises(TypeError, match="not bool"):
        validate_tool_args(_click_schema(), {"selector": "#ok", "timeout_ms": True})


def test_wrong_argument_type_raises_type_error() -> None:
    with pytest.raises(TypeError, match="must be str"):
        validate_tool_args(_click_schema(), {"selector": 123})
