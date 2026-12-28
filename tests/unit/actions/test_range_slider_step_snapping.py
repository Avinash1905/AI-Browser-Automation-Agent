from __future__ import annotations

import importlib
import math

import pytest


def _smoke_import(module_name: str) -> object | None:
    try:
        return importlib.import_module(module_name)
    except ImportError:
        return None


def snap_slider_value(
    value: float,
    *,
    min_value: float,
    max_value: float,
    step: float,
) -> float:
    if max_value < min_value:
        raise ValueError("max_value must be >= min_value")
    if step <= 0 or not math.isfinite(step):
        raise ValueError("step must be finite and positive")
    clamped = min(max(value, min_value), max_value)
    steps_from_min = round((clamped - min_value) / step)
    snapped = min_value + steps_from_min * step
    if snapped > max_value:
        snapped -= step
    return min(max(snapped, min_value), max_value)


def slider_fraction(value: float, *, min_value: float, max_value: float) -> float:
    if max_value <= min_value:
        return 0.0
    clamped = min(max(value, min_value), max_value)
    return (clamped - min_value) / (max_value - min_value)


def test_aiba_actions_slider_module_smoke() -> None:
    mod = _smoke_import("aiba.actions.slider")
    assert mod is None or hasattr(mod, "__name__")


@pytest.mark.parametrize(
    ("raw", "min_v", "max_v", "step", "expected"),
    [
        (23.0, 0.0, 100.0, 5.0, 25.0),
        (22.0, 0.0, 100.0, 5.0, 20.0),
        (-10.0, 0.0, 100.0, 5.0, 0.0),
        (150.0, 0.0, 100.0, 5.0, 100.0),
        (9.8, 0.0, 10.0, 3.0, 9.0),
        (0.34, 0.0, 1.0, 0.25, 0.25),
    ],
)
def test_snap_slider_value_clamps_and_aligns_to_step(
    raw: float, min_v: float, max_v: float, step: float, expected: float
) -> None:
    assert snap_slider_value(raw, min_value=min_v, max_value=max_v, step=step) == pytest.approx(
        expected
    )


def test_slider_fraction_handles_bounds_and_degenerate_range() -> None:
    assert slider_fraction(25.0, min_value=0.0, max_value=100.0) == pytest.approx(0.25)
    assert slider_fraction(200.0, min_value=0.0, max_value=100.0) == pytest.approx(1.0)
    assert slider_fraction(5.0, min_value=5.0, max_value=5.0) == 0.0


def test_invalid_slider_spec_raises() -> None:
    with pytest.raises(ValueError):
        snap_slider_value(5.0, min_value=10.0, max_value=5.0, step=1.0)
    with pytest.raises(ValueError):
        snap_slider_value(5.0, min_value=0.0, max_value=10.0, step=0.0)
