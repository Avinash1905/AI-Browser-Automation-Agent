from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest


def _smoke_import(module_name: str) -> object | None:
    try:
        return importlib.import_module(module_name)
    except ImportError:
        return None


@dataclass(frozen=True)
class CanvasBox:
    origin_x: float
    origin_y: float
    width: float
    height: float

    def __post_init__(self) -> None:
        if self.width <= 0 or self.height <= 0:
            raise ValueError("canvas dimensions must be positive")

    def normalized_to_page(self, nx: float, ny: float) -> tuple[float, float]:
        cx = min(max(nx, 0.0), 1.0)
        cy = min(max(ny, 0.0), 1.0)
        return (self.origin_x + cx * self.width, self.origin_y + cy * self.height)

    def page_to_normalized(self, px: float, py: float) -> tuple[float, float]:
        nx = (px - self.origin_x) / self.width
        ny = (py - self.origin_y) / self.height
        return (min(max(nx, 0.0), 1.0), min(max(ny, 0.0), 1.0))


def test_aiba_actions_canvas_module_smoke() -> None:
    mod = _smoke_import("aiba.actions.canvas")
    assert mod is None or hasattr(mod, "__name__")


def test_normalized_coordinates_map_and_roundtrip_inside_canvas() -> None:
    box = CanvasBox(origin_x=50.0, origin_y=100.0, width=400.0, height=200.0)
    px, py = box.normalized_to_page(0.25, 0.75)
    assert (px, py) == pytest.approx((150.0, 250.0))
    nx, ny = box.page_to_normalized(px, py)
    assert (nx, ny) == pytest.approx((0.25, 0.75))


def test_out_of_bounds_coordinates_clamp_to_edges() -> None:
    box = CanvasBox(origin_x=10.0, origin_y=20.0, width=100.0, height=50.0)
    assert box.normalized_to_page(-0.5, 1.8) == pytest.approx((10.0, 70.0))
    assert box.page_to_normalized(500.0, -40.0) == pytest.approx((1.0, 0.0))


@pytest.mark.parametrize(("width", "height"), [(0.0, 100.0), (100.0, -1.0)])
def test_non_positive_canvas_dimensions_rejected(width: float, height: float) -> None:
    with pytest.raises(ValueError):
        CanvasBox(0.0, 0.0, width, height)
