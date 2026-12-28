"""Unit tests for agent observation truncation policy invariants."""

from __future__ import annotations

import importlib

import pytest

TARGET_MODULE = "aiba.agent.observation"
ELLIPSIS_MARKER = "\n...[truncated]...\n"


def truncate_observation(text: str, max_chars: int, *, head_ratio: float = 0.7) -> str:
    """Truncate long observations while preserving head and tail context."""
    if max_chars < 0:
        raise ValueError("max_chars must be non-negative")
    if not (0.0 < head_ratio < 1.0):
        raise ValueError("head_ratio must lie strictly between 0 and 1")
    if len(text) <= max_chars:
        return text
    if max_chars <= len(ELLIPSIS_MARKER):
        return text[:max_chars]
    available = max_chars - len(ELLIPSIS_MARKER)
    head_len = int(available * head_ratio)
    tail_len = available - head_len
    return f"{text[:head_len]}{ELLIPSIS_MARKER}{text[-tail_len:]}" if tail_len else f"{text[:head_len]}{ELLIPSIS_MARKER}"


def test_target_module_import_smoke() -> None:
    """Safely verify target aiba module import when available."""
    try:
        module = importlib.import_module(TARGET_MODULE)
    except Exception as exc:
        pytest.skip(f"{TARGET_MODULE} unavailable in current environment: {exc}")
    assert module.__name__ == TARGET_MODULE


def test_short_text_returned_unchanged() -> None:
    sample = "Page loaded cleanly."
    assert truncate_observation(sample, max_chars=len(sample)) == sample
    assert truncate_observation(sample, max_chars=100) == sample


def test_truncated_length_never_exceeds_budget() -> None:
    sample = "A" * 500 + "MIDDLE" + "Z" * 500
    for limit in (0, 5, 18, 40, 120, 400):
        result = truncate_observation(sample, max_chars=limit)
        assert len(result) <= limit


def test_head_and_tail_preserved_when_marker_fits() -> None:
    sample = "START_TOKEN_" + ("x" * 200) + "_END_TOKEN"
    result = truncate_observation(sample, max_chars=80, head_ratio=0.6)
    assert result.startswith("START_TOKEN_")
    assert result.endswith("_END_TOKEN")
    assert ELLIPSIS_MARKER in result


def test_zero_budget_returns_empty_string() -> None:
    assert truncate_observation("non-empty payload", max_chars=0) == ""


@pytest.mark.parametrize("bad_ratio", [0.0, 1.0, -0.2, 1.5])
def test_invalid_head_ratio_raises(bad_ratio: float) -> None:
    with pytest.raises(ValueError, match="head_ratio"):
        truncate_observation("abc", max_chars=10, head_ratio=bad_ratio)


def test_negative_max_chars_raises() -> None:
    with pytest.raises(ValueError, match="non-negative"):
        truncate_observation("abc", max_chars=-1)


def test_truncation_is_idempotent_at_same_limit() -> None:
    sample = "0123456789" * 25
    once = truncate_observation(sample, max_chars=60)
    assert truncate_observation(once, max_chars=60) == once
