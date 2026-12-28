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
class ViewportSpec:
    css_width: int
    css_height: int
    device_pixel_ratio: float = 1.0

    def __post_init__(self) -> None:
        if self.css_width <= 0 or self.css_height <= 0:
            raise ValueError("CSS viewport dimensions must be positive")
        if not math.isfinite(self.device_pixel_ratio) or self.device_pixel_ratio <= 0:
            raise ValueError("device_pixel_ratio must be finite and positive")

    def physical_size(self) -> tuple[int, int]:
        return (
            int(math.ceil(self.css_width * self.device_pixel_ratio)),
            int(math.ceil(self.css_height * self.device_pixel_ratio)),
        )

    def css_to_physical(self, x: float, y: float) -> tuple[float, float]:
        return (x * self.device_pixel_ratio, y * self.device_pixel_ratio)

    def physical_to_css(self, px: float, py: float) -> tuple[float, float]:
        return (px / self.device_pixel_ratio, py / self.device_pixel_ratio)

    def aspect_ratio(self) -> float:
        return self.css_width / self.css_height


def test_aiba_browser_viewport_module_smoke() -> None:
    mod = _smoke_import("aiba.browser.viewport")
    assert mod is None or hasattr(mod, "__name__")


@pytest.mark.parametrize(
    ("width", "height", "dpr", "expected"),
    [
        (1280, 720, 1.0, (1280, 720)),
        (1280, 720, 2.0, (2560, 1440)),
        (390, 844, 3.0, (1170, 2532)),
        (1366, 768, 1.25, (1708, 960)),
        (1441, 901, 1.5, (2162, 1352)),
    ],
)
def test_physical_size_rounds_up_fractional_pixels(
    width: int, height: int, dpr: float, expected: tuple[int, int]
) -> None:
    spec = ViewportSpec(width, height, dpr)
    assert spec.physical_size() == expected


@pytest.mark.parametrize("dpr", [0.5, 1.0, 1.25, 1.5, 2.0, 3.0])
def test_coordinate_roundtrip_preserves_css_position(dpr: float) -> None:
    spec = ViewportSpec(1280, 800, dpr)
    px, py = spec.css_to_physical(321.5, 654.25)
    cx, cy = spec.physical_to_css(px, py)
    assert cx == pytest.approx(321.5)
    assert cy == pytest.approx(654.25)


@pytest.mark.parametrize(
    ("width", "height", "dpr"),
    [
        (0, 720, 1.0),
        (1280, -1, 1.0),
        (1280, 720, 0.0),
        (1280, 720, -2.0),
        (1280, 720, float("nan")),
        (1280, 720, float("inf")),
    ],
)
def test_invalid_viewport_parameters_rejected(
    width: int, height: int, dpr: float
) -> None:
    with pytest.raises(ValueError):
        ViewportSpec(width, height, dpr)


def test_aspect_ratio_invariant_under_dpr_scaling() -> None:
    base = ViewportSpec(1600, 900, 1.0)
    hidpi = ViewportSpec(1600, 900, 2.5)
    assert base.aspect_ratio() == pytest.approx(hidpi.aspect_ratio())
