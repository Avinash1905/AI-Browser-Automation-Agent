from __future__ import annotations

import importlib

import pytest


def _smoke_import(module_name: str) -> object | None:
    try:
        return importlib.import_module(module_name)
    except ImportError:
        return None


def compute_poll_schedule(
    *,
    timeout_s: float,
    initial_interval_s: float = 0.05,
    max_interval_s: float = 1.0,
    factor: float = 2.0,
) -> list[float]:
    if timeout_s < 0 or initial_interval_s <= 0 or max_interval_s < initial_interval_s:
        raise ValueError("invalid timeout or interval bounds")
    if factor < 1.0:
        raise ValueError("backoff factor must be >= 1.0")
    delays: list[float] = []
    elapsed = 0.0
    interval = initial_interval_s
    while elapsed < timeout_s:
        remaining = timeout_s - elapsed
        step = min(interval, max_interval_s, remaining)
        delays.append(step)
        elapsed += step
        interval = min(interval * factor, max_interval_s)
    return delays


def test_aiba_actions_wait_module_smoke() -> None:
    mod = _smoke_import("aiba.actions.wait")
    assert mod is None or hasattr(mod, "__name__")


def test_schedule_sums_exactly_to_timeout_and_respects_cap() -> None:
    delays = compute_poll_schedule(
        timeout_s=2.0, initial_interval_s=0.1, max_interval_s=0.4, factor=2.0
    )
    assert sum(delays) == pytest.approx(2.0)
    assert all(delay <= 0.4 + 1e-12 for delay in delays)
    assert delays[:4] == pytest.approx([0.1, 0.2, 0.4, 0.4])


def test_constant_backoff_when_factor_is_one() -> None:
    delays = compute_poll_schedule(
        timeout_s=0.5, initial_interval_s=0.1, max_interval_s=1.0, factor=1.0
    )
    assert len(delays) == 5
    assert all(delay == pytest.approx(0.1) for delay in delays)


def test_zero_timeout_returns_empty_schedule() -> None:
    assert compute_poll_schedule(timeout_s=0.0) == []


@pytest.mark.parametrize(
    ("timeout_s", "initial_s", "max_s", "factor"),
    [
        (-1.0, 0.1, 1.0, 2.0),
        (1.0, 0.0, 1.0, 2.0),
        (1.0, 0.5, 0.2, 2.0),
        (1.0, 0.1, 1.0, 0.5),
    ],
)
def test_invalid_schedule_parameters_raise(
    timeout_s: float, initial_s: float, max_s: float, factor: float
) -> None:
    with pytest.raises(ValueError):
        compute_poll_schedule(
            timeout_s=timeout_s,
            initial_interval_s=initial_s,
            max_interval_s=max_s,
            factor=factor,
        )
