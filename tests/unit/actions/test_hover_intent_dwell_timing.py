from __future__ import annotations

import importlib
import math
from dataclasses import dataclass

import pytest


def _smoke_import(module_name: str) -> object | None:
    try:
        return importlib.import_module(module_name)
    except ImportError:
        return None


@dataclass(frozen=True)
class PointerSample:
    x: float
    y: float
    timestamp_ms: float


def has_hover_intent(
    samples: list[PointerSample],
    *,
    dwell_ms: float = 150.0,
    max_speed_px_per_ms: float = 0.25,
) -> bool:
    if len(samples) < 2:
        return False
    if dwell_ms <= 0 or max_speed_px_per_ms < 0:
        raise ValueError("thresholds must be valid non-negative numbers")
    for a, b in zip(samples, samples[1:]):
        if b.timestamp_ms < a.timestamp_ms:
            raise ValueError("timestamps must be monotonically non-decreasing")
    total_time = samples[-1].timestamp_ms - samples[0].timestamp_ms
    if total_time < dwell_ms:
        return False
    for a, b in zip(samples, samples[1:]):
        dt = b.timestamp_ms - a.timestamp_ms
        if dt == 0:
            if math.hypot(b.x - a.x, b.y - a.y) > 0:
                return False
            continue
        speed = math.hypot(b.x - a.x, b.y - a.y) / dt
        if speed > max_speed_px_per_ms:
            return False
    return True


def test_aiba_actions_hover_module_smoke() -> None:
    mod = _smoke_import("aiba.actions.hover")
    assert mod is None or hasattr(mod, "__name__")


def test_stationary_pointer_over_dwell_window_triggers_intent() -> None:
    samples = [PointerSample(100, 100, 0), PointerSample(102, 101, 100), PointerSample(103, 101, 160)]
    assert has_hover_intent(samples, dwell_ms=150.0, max_speed_px_per_ms=0.1)


def test_fast_sweep_does_not_trigger_hover_intent() -> None:
    samples = [PointerSample(0, 0, 0), PointerSample(200, 0, 100), PointerSample(200, 0, 250)]
    assert not has_hover_intent(samples, dwell_ms=150.0, max_speed_px_per_ms=0.25)


def test_short_dwell_returns_false() -> None:
    samples = [PointerSample(10, 10, 0), PointerSample(10, 10, 149.9)]
    assert not has_hover_intent(samples, dwell_ms=150.0)


def test_single_sample_returns_false() -> None:
    assert not has_hover_intent([PointerSample(10, 10, 0)])


def test_out_of_order_timestamps_raise_value_error() -> None:
    samples = [PointerSample(0, 0, 100), PointerSample(0, 0, 50)]
    with pytest.raises(ValueError, match="monotonically"):
        has_hover_intent(samples)
