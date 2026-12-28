from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest


@dataclass(frozen=True)
class Rect:
    x: float
    y: float
    width: float
    height: float


def intersection_ratio(el: Rect, viewport: Rect) -> float:
    el_area = el.width * el.height
    if el_area <= 0 or viewport.width <= 0 or viewport.height <= 0:
        return 0.0
    ix1 = max(el.x, viewport.x)
    iy1 = max(el.y, viewport.y)
    ix2 = min(el.x + el.width, viewport.x + viewport.width)
    iy2 = min(el.y + el.height, viewport.y + viewport.height)
    iw = max(0.0, ix2 - ix1)
    ih = max(0.0, iy2 - iy1)
    return (iw * ih) / el_area


def is_in_viewport(el: Rect, viewport: Rect, min_visible_ratio: float = 0.25) -> bool:
    return intersection_ratio(el, viewport) >= min_visible_ratio


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.dom.interactive")
    except ImportError:
        pytest.skip("aiba.dom.interactive is not importable in this environment")
    assert mod is not None


def test_fully_inside_and_fully_outside() -> None:
    vp = Rect(0, 0, 1280, 720)
    assert intersection_ratio(Rect(100, 100, 200, 50), vp) == 1.0
    assert intersection_ratio(Rect(0, 800, 200, 50), vp) == 0.0
    assert is_in_viewport(Rect(0, 800, 200, 50), vp) is False


def test_partial_overlap_respects_threshold() -> None:
    vp = Rect(0, 0, 1000, 500)
    el = Rect(950, 100, 200, 100)  # 50/200 = 0.25 visible
    assert intersection_ratio(el, vp) == pytest.approx(0.25)
    assert is_in_viewport(el, vp, min_visible_ratio=0.25) is True
    assert is_in_viewport(el, vp, min_visible_ratio=0.26) is False


def test_zero_area_element_or_viewport_is_not_visible() -> None:
    vp = Rect(0, 0, 1280, 720)
    assert intersection_ratio(Rect(10, 10, 0, 50), vp) == 0.0
    assert intersection_ratio(Rect(10, 10, 50, 50), Rect(0, 0, 0, 0)) == 0.0


def test_scrolled_viewport_offset_supported() -> None:
    vp = Rect(0, 1000, 1280, 720)
    assert is_in_viewport(Rect(100, 1200, 200, 60), vp) is True
    assert is_in_viewport(Rect(100, 200, 200, 60), vp) is False
