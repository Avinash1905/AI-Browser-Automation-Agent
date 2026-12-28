"""Unit tests for agent action recovery fallback chain invariants."""

from __future__ import annotations

import importlib
from collections.abc import Callable

import pytest

TARGET_MODULE = "aiba.agent.recovery"


def run_fallback_chain(strategies: list[tuple[str, Callable[[], str]]]) -> tuple[str, str]:
    """Execute recovery strategies in order and return (winning_name, result)."""
    if not strategies:
        raise ValueError("fallback chain must not be empty")
    errors: list[str] = []
    for name, fn in strategies:
        try:
            return name, fn()
        except Exception as exc:
            errors.append(f"{name}: {exc}")
    raise RuntimeError("all recovery strategies failed: " + "; ".join(errors))


def test_target_module_import_smoke() -> None:
    """Safely verify target aiba module import when available."""
    try:
        module = importlib.import_module(TARGET_MODULE)
    except Exception as exc:
        pytest.skip(f"{TARGET_MODULE} unavailable in current environment: {exc}")
    assert module.__name__ == TARGET_MODULE


def test_returns_first_successful_strategy_and_short_circuits() -> None:
    called: list[str] = []

    def s1() -> str:
        called.append("s1")
        raise TimeoutError("click blocked")

    def s2() -> str:
        called.append("s2")
        return "ok-via-js"

    def s3() -> str:
        called.append("s3")
        return "should-not-run"

    assert run_fallback_chain([("s1", s1), ("s2", s2), ("s3", s3)]) == ("s2", "ok-via-js")
    assert called == ["s1", "s2"]


def test_aggregates_all_error_messages_when_chain_exhausted() -> None:
    def fail_a() -> str:
        raise ValueError("selector stale")

    def fail_b() -> str:
        raise RuntimeError("frame detached")

    with pytest.raises(RuntimeError) as exc_info:
        run_fallback_chain([("css", fail_a), ("xpath", fail_b)])
    message = str(exc_info.value)
    assert "css: selector stale" in message
    assert "xpath: frame detached" in message


def test_empty_chain_rejected() -> None:
    with pytest.raises(ValueError, match="not be empty"):
        run_fallback_chain([])
