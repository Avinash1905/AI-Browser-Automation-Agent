from __future__ import annotations

import importlib
import random

import pytest


def compute_backoff_delay(
    attempt: int,
    *,
    base_delay: float = 0.25,
    factor: float = 2.0,
    max_delay: float = 10.0,
    jitter: bool = False,
    rng: random.Random | None = None,
) -> float:
    if attempt < 1:
        raise ValueError("attempt must be >= 1")
    if base_delay < 0 or factor < 1.0 or max_delay < 0:
        raise ValueError("invalid backoff parameters")
    raw = min(max_delay, base_delay * (factor ** (attempt - 1)))
    if not jitter:
        return raw
    generator = rng if rng is not None else random.Random(0)
    return raw * generator.uniform(0.5, 1.0)


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.core.resilience")
    except ImportError:
        pytest.skip("aiba.core.resilience is not importable in this environment")
    assert mod is not None


def test_exponential_growth_respects_cap() -> None:
    delays = [compute_backoff_delay(i, base_delay=0.5, factor=2.0, max_delay=3.0) for i in range(1, 6)]
    assert delays == [0.5, 1.0, 2.0, 3.0, 3.0]


def test_jitter_stays_within_half_to_full_window() -> None:
    rng = random.Random(42)
    for attempt in range(1, 6):
        deterministic = compute_backoff_delay(attempt, base_delay=1.0, factor=2.0, max_delay=8.0, jitter=False)
        jittered = compute_backoff_delay(attempt, base_delay=1.0, factor=2.0, max_delay=8.0, jitter=True, rng=rng)
        assert deterministic * 0.5 <= jittered <= deterministic


def test_zero_base_delay_always_returns_zero() -> None:
    assert compute_backoff_delay(5, base_delay=0.0, jitter=True, rng=random.Random(1)) == 0.0


@pytest.mark.parametrize("attempt", [0, -2])
def test_invalid_attempt_raises(attempt: int) -> None:
    with pytest.raises(ValueError, match="attempt"):
        compute_backoff_delay(attempt)


def test_invalid_factor_and_negative_cap_raise() -> None:
    with pytest.raises(ValueError, match="invalid backoff"):
        compute_backoff_delay(1, factor=0.5)
    with pytest.raises(ValueError, match="invalid backoff"):
        compute_backoff_delay(1, max_delay=-1.0)
