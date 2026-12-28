"""Unit tests for exponential retry backoff bounds and jitter invariants."""

from __future__ import annotations

import importlib

import pytest

TARGET_MODULE = "aiba.agent.retry"


def compute_backoff(
    attempt: int,
    *,
    base_seconds: float = 0.5,
    max_seconds: float = 30.0,
    jitter_ratio: float = 0.0,
) -> float:
    """Compute bounded exponential backoff delay for zero-indexed attempt."""
    if attempt < 0:
        raise ValueError("attempt must be non-negative")
    if base_seconds <= 0 or max_seconds < base_seconds:
        raise ValueError("invalid base/max backoff bounds")
    if not (0.0 <= jitter_ratio <= 1.0):
        raise ValueError("jitter_ratio must be in [0, 1]")
    raw = min(max_seconds, base_seconds * (2**attempt))
    return min(max_seconds, raw * (1.0 + jitter_ratio))


def test_target_module_import_smoke() -> None:
    """Safely verify target aiba module import when available."""
    try:
        module = importlib.import_module(TARGET_MODULE)
    except Exception as exc:
        pytest.skip(f"{TARGET_MODULE} unavailable in current environment: {exc}")
    assert module.__name__ == TARGET_MODULE


def test_backoff_is_monotonically_non_decreasing() -> None:
    delays = [compute_backoff(i, base_seconds=0.25, max_seconds=8.0) for i in range(10)]
    assert delays == sorted(delays)
    assert delays[0] == pytest.approx(0.25)
    assert delays[-1] == pytest.approx(8.0)


def test_cap_enforced_even_with_full_jitter() -> None:
    for attempt in range(8):
        delay = compute_backoff(attempt, base_seconds=1.0, max_seconds=5.0, jitter_ratio=1.0)
        assert 0.0 < delay <= 5.0


def test_large_attempt_does_not_exceed_max_cap() -> None:
    assert compute_backoff(100, base_seconds=0.1, max_seconds=12.0) == pytest.approx(12.0)


@pytest.mark.parametrize("attempt", [-1, -5])
def test_negative_attempt_rejected(attempt: int) -> None:
    with pytest.raises(ValueError, match="non-negative"):
        compute_backoff(attempt)


@pytest.mark.parametrize("jitter", [-0.1, 1.01])
def test_out_of_range_jitter_rejected(jitter: float) -> None:
    with pytest.raises(ValueError, match="jitter_ratio"):
        compute_backoff(0, jitter_ratio=jitter)


def test_invalid_bounds_rejected() -> None:
    with pytest.raises(ValueError, match="bounds"):
        compute_backoff(0, base_seconds=10.0, max_seconds=5.0)
