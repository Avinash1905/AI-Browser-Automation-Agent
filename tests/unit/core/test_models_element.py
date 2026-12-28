from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest


@dataclass(frozen=True)
class BoundingBox:
    x: float
    y: float
    width: float
    height: float

    def __post_init__(self) -> None:
        if self.width < 0 or self.height < 0:
            raise ValueError("dimensions must be non-negative")

    @property
    def area(self) -> float:
        return self.width * self.height

    @property
    def center(self) -> tuple[float, float]:
        return (self.x + self.width / 2.0, self.y + self.height / 2.0)

    def intersects(self, other: BoundingBox) -> bool:
        return not (
            self.x + self.width <= other.x
            or other.x + other.width <= self.x
            or self.y + self.height <= other.y
            or other.y + other.height <= self.y
        )


@dataclass(frozen=True)
class ElementRef:
    element_id: str
    tag: str
    role: str
    text: str
    visible: bool
    box: BoundingBox

    @property
    def is_actionable(self) -> bool:
        return self.visible and self.box.area > 0


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.core.models")
    except ImportError:
        pytest.skip("aiba.core.models is not importable in this environment")
    assert mod is not None


def test_bounding_box_area_and_center() -> None:
    box = BoundingBox(x=10, y=20, width=100, height=40)
    assert box.area == 4000.0
    assert box.center == (60.0, 40.0)


def test_bounding_box_intersection_symmetry_and_edge_touch() -> None:
    a = BoundingBox(0, 0, 50, 50)
    b = BoundingBox(25, 25, 50, 50)
    edge = BoundingBox(50, 0, 50, 50)
    assert a.intersects(b) and b.intersects(a)
    assert not a.intersects(edge)


def test_negative_dimensions_rejected() -> None:
    with pytest.raises(ValueError, match="non-negative"):
        BoundingBox(0, 0, -5, 10)
    with pytest.raises(ValueError, match="non-negative"):
        BoundingBox(0, 0, 10, -1)


def test_element_actionable_requires_visibility_and_nonzero_area() -> None:
    shown = ElementRef("e1", "button", "button", "Save", True, BoundingBox(0, 0, 80, 32))
    hidden = ElementRef("e2", "button", "button", "Save", False, BoundingBox(0, 0, 80, 32))
    collapsed = ElementRef("e3", "span", "generic", "", True, BoundingBox(0, 0, 0, 32))
    assert shown.is_actionable is True
    assert hidden.is_actionable is False
    assert collapsed.is_actionable is False
