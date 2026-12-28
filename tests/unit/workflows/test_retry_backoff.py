from __future__ import annotations

import importlib

import pytest

RETRYABLE_ERRORS = frozenset({"timeout", "network_reset", "stale_element", "rate_limited"})


def _backoff_delay(
    attempt: int,
    base_seconds: float = 0.5,
    max_seconds: float = 30.0,
    jitter_ratio: float = 0.2,
    jitter_sample: float = 0.5,
) -> float:
    if attempt < 0:
        raise ValueError("attempt must be non-negative")
    if not (0.0 <= jitter_sample <= 1.0):
        raise ValueError("jitter_sample must be in [0, 1]")
    raw = min(max_seconds, base_seconds * (2 ** attempt))
    delta = raw * jitter_ratio * (2.0 * jitter_sample - 1.0)
    return max(0.0, raw + delta)


def _should_retry(error_code: str, attempt: int, max_attempts: int) -> bool:
    if attempt < 0 or max_attempts <= 0:
        return False
    return error_code in RETRYABLE_ERRORS and attempt < max_attempts - 1


def test_aiba_retry_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.workflows.retry")
    except ImportError:
        pytest.skip("aiba.workflows.retry is not installed in this environment")
    assert mod is not None


def test_exponential_backoff_grows_and_caps_at_max() -> None:
    d0 = _backoff_delay(0, base_seconds=1.0, max_seconds=10.0, jitter_ratio=0.0)
    d1 = _backoff_delay(1, base_seconds=1.0, max_seconds=10.0, jitter_ratio=0.0)
    d2 = _backoff_delay(2, base_seconds=1.0, max_seconds=10.0, jitter_ratio=0.0)
    d9 = _backoff_delay(9, base_seconds=1.0, max_seconds=10.0, jitter_ratio=0.0)
    assert (d0, d1, d2, d9) == (1.0, 2.0, 4.0, 10.0)


def test_jitter_stays_within_configured_band() -> None:
    low = _backoff_delay(2, base_seconds=1.0, max_seconds=30.0, jitter_ratio=0.25, jitter_sample=0.0)
    mid = _backoff_delay(2, base_seconds=1.0, max_seconds=30.0, jitter_ratio=0.25, jitter_sample=0.5)
    high = _backoff_delay(2, base_seconds=1.0, max_seconds=30.0, jitter_ratio=0.25, jitter_sample=1.0)
    assert low == pytest.approx(3.0)
    assert mid == pytest.approx(4.0)
    assert high == pytest.approx(5.0)


def test_should_retry_respects_error_class_and_attempt_budget() -> None:
    assert _should_retry("timeout", attempt=0, max_attempts=3)
    assert _should_retry("stale_element", attempt=1, max_attempts=3)
    assert not _should_retry("timeout", attempt=2, max_attempts=3)
    assert not _should_retry("auth_denied", attempt=0, max_attempts=3)


def test_invalid_attempt_or_jitter_sample_raises() -> None:
    with pytest.raises(ValueError, match="attempt"):
        _backoff_delay(-1)
    with pytest.raises(ValueError, match="jitter_sample"):
        _backoff_delay(0, jitter_sample=1.2)
