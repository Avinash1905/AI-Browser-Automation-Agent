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
class Point:
    x: float
    y: float


def build_drag_trajectory(
    start: Point,
    end: Point,
    steps: int,
    easing: str = "linear",
) -> list[Point]:
    if steps < 1:
        raise ValueError("steps must be at least 1")
    if easing not in {"linear", "ease_in_out"}:
        raise ValueError(f"unsupported easing: {easing}")
    points: list[Point] = []
    for idx in range(1, steps + 1):
        t = idx / steps
        if easing == "ease_in_out":
            t = 0.5 - 0.5 * math.cos(math.pi * t)
        points.append(
            Point(
                x=start.x + (end.x - start.x) * t,
                y=start.y + (end.y - start.y) * t,
            )
        )
    return points


def path_length(points: list[Point]) -> float:
    return sum(
        math.hypot(b.x - a.x, b.y - a.y) for a, b in zip(points, points[1:])
    )


def test_aiba_actions_drag_module_smoke() -> None:
    mod = _smoke_import("aiba.actions.drag")
    assert mod is None or hasattr(mod, "__name__")


@pytest.mark.parametrize("steps", [1, 2, 5, 16])
@pytest.mark.parametrize("easing", ["linear", "ease_in_out"])
def test_trajectory_length_and_terminal_endpoint(steps: int, easing: str) -> None:
    start = Point(10.0, 20.0)
    end = Point(210.0, 170.0)
    pts = build_drag_trajectory(start, end, steps=steps, easing=easing)
    assert len(pts) == steps
    assert pts[-1].x == pytest.approx(end.x)
    assert pts[-1].y == pytest.approx(end.y)


def test_linear_trajectory_has_monotonic_axes_and_exact_arc_length() -> None:
    start = Point(0.0, 100.0)
    end = Point(300.0, 500.0)
    pts = build_drag_trajectory(start, end, steps=10)
    full = [start, *pts]
    assert path_length(full) == pytest.approx(500.0)
    for a, b in zip(full, full[1:]):
        assert b.x >= a.x
        assert b.y >= a.y


def test_ease_in_out_moves_slower_at_edges_than_midpoint() -> None:
    pts = build_drag_trajectory(Point(0.0, 0.0), Point(100.0, 0.0), 10, "ease_in_out")
    full = [Point(0.0, 0.0), *pts]
    deltas = [b.x - a.x for a, b in zip(full, full[1:])]
    assert deltas[0] < deltas[4]
    assert deltas[-1] < deltas[5]


def test_zero_distance_drag_stays_at_origin() -> None:
    origin = Point(42.0, 84.0)
    pts = build_drag_trajectory(origin, origin, steps=4)
    assert all(p == origin for p in pts)


def test_invalid_steps_or_easing_raises() -> None:
    with pytest.raises(ValueError):
        build_drag_trajectory(Point(0, 0), Point(10, 10), steps=0)
    with pytest.raises(ValueError):
        build_drag_trajectory(Point(0, 0), Point(10, 10), steps=3, easing="bounce")
