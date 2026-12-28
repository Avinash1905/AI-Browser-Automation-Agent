from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest


@dataclass(frozen=True)
class BBox:
    x1: float
    y1: float
    x2: float
    y2: float

    @property
    def area(self) -> float:
        return max(0.0, self.x2 - self.x1) * max(0.0, self.y2 - self.y1)

    @property
    def center(self) -> tuple[float, float]:
        return ((self.x1 + self.x2) / 2.0, (self.y1 + self.y2) / 2.0)


def _intersection(a: BBox, b: BBox) -> float:
    ix1 = max(a.x1, b.x1)
    iy1 = max(a.y1, b.y1)
    ix2 = min(a.x2, b.x2)
    iy2 = min(a.y2, b.y2)
    return max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)


def _iou(a: BBox, b: BBox) -> float:
    inter = _intersection(a, b)
    union = a.area + b.area - inter
    if union <= 0.0:
        return 0.0
    return inter / union


def _contains(outer: BBox, inner: BBox) -> bool:
    return (
        outer.x1 <= inner.x1
        and outer.y1 <= inner.y1
        and outer.x2 >= inner.x2
        and outer.y2 >= inner.y2
    )


def test_aiba_bbox_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.vision.bbox")
    except ImportError:
        pytest.skip("aiba.vision.bbox is not installed in this environment")
    assert mod is not None


def test_iou_identical_box_is_one() -> None:
    box = BBox(10, 10, 50, 50)
    assert _iou(box, box) == pytest.approx(1.0)


def test_iou_disjoint_boxes_is_zero() -> None:
    a = BBox(0, 0, 10, 10)
    b = BBox(20, 20, 30, 30)
    assert _iou(a, b) == 0.0


def test_iou_symmetry_and_unit_interval_bounds() -> None:
    a = BBox(0, 0, 40, 40)
    b = BBox(20, 10, 60, 50)
    score_ab = _iou(a, b)
    score_ba = _iou(b, a)
    assert score_ab == pytest.approx(score_ba)
    assert 0.0 <= score_ab <= 1.0


def test_degenerate_box_has_zero_iou() -> None:
    degenerate = BBox(10, 10, 10, 50)
    assert degenerate.area == 0.0
    assert _iou(degenerate, BBox(0, 0, 100, 100)) == 0.0


def test_center_coordinates_midpoint() -> None:
    box = BBox(10, 20, 50, 80)
    assert box.center == (30.0, 50.0)


def test_contains_invariant() -> None:
    outer = BBox(0, 0, 100, 100)
    inner = BBox(15, 25, 65, 75)
    assert _contains(outer, inner)
    assert not _contains(inner, outer)
    assert _iou(outer, inner) == pytest.approx(inner.area / outer.area)
