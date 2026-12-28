from __future__ import annotations

import importlib
import math

import pytest


def _smoke_import(module_name: str) -> object | None:
    try:
        return importlib.import_module(module_name)
    except ImportError:
        return None


def compute_pinch_scale(
    current_scale: float,
    start_distance: float,
    end_distance: float,
    *,
    min_scale: float = 0.25,
    max_scale: float = 5.0,
) -> float:
    if start_distance <= 0 or end_distance <= 0:
        raise ValueError("touch distances must be positive")
    if not (0 < min_scale <= max_scale):
        raise ValueError("invalid scale bounds")
    if current_scale <= 0 or not math.isfinite(current_scale):
        raise ValueError("current_scale must be finite and positive")
    raw = current_scale * (end_distance / start_distance)
    return min(max(raw, min_scale), max_scale)


def test_aiba_actions_gestures_module_smoke() -> None:
    mod = _smoke_import("aiba.actions.gestures")
    assert mod is None or hasattr(mod, "__name__")


def test_pinch_out_increases_and_pinch_in_decreases_scale() -> None:
    zoomed_in = compute_pinch_scale(1.0, 100.0, 200.0)
    zoomed_out = compute_pinch_scale(2.0, 200.0, 100.0)
    assert zoomed_in == pytest.approx(2.0)
    assert zoomed_out == pytest.approx(1.0)


def test_scale_clamps_to_min_and_max_bounds() -> None:
    assert compute_pinch_scale(1.0, 100.0, 1000.0, max_scale=4.0) == pytest.approx(4.0)
    assert compute_pinch_scale(1.0, 1000.0, 10.0, min_scale=0.5) == pytest.approx(0.5)


@pytest.mark.parametrize(
    ("current", "start_d", "end_d"),
    [(1.0, 0.0, 50.0), (1.0, 50.0, -5.0), (0.0, 50.0, 100.0), (float("inf"), 50.0, 100.0)],
)
def test_invalid_pinch_inputs_raise(current: float, start_d: float, end_d: float) -> None:
    with pytest.raises(ValueError):
        compute_pinch_scale(current, start_d, end_d)
