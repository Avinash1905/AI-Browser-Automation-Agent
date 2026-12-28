from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest


@dataclass(frozen=True)
class ElementBox:
    element_id: str
    x1: int
    y1: int
    x2: int
    y2: int
    z_index: int = 0


def _unproject_point(nx: float, ny: float, width: int, height: int) -> tuple[int, int]:
    if not (0.0 <= nx <= 1.0 and 0.0 <= ny <= 1.0):
        raise ValueError("normalized coordinates must be within [0, 1]")
    if width <= 0 or height <= 0:
        raise ValueError("viewport dimensions must be positive")
    return (round(nx * (width - 1)), round(ny * (height - 1)))


def _hit_test(elements: list[ElementBox], px: int, py: int) -> ElementBox | None:
    hits = [e for e in elements if e.x1 <= px <= e.x2 and e.y1 <= py <= e.y2]
    if not hits:
        return None
    # Highest z-index wins; ties break toward smallest area, then element_id.
    return min(
        hits,
        key=lambda e: (-e.z_index, (e.x2 - e.x1) * (e.y2 - e.y1), e.element_id),
    )


def test_aiba_grounding_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.vision.grounding")
    except ImportError:
        pytest.skip("aiba.vision.grounding is not installed in this environment")
    assert mod is not None


def test_unproject_corners_and_center() -> None:
    assert _unproject_point(0.0, 0.0, 1280, 720) == (0, 0)
    assert _unproject_point(1.0, 1.0, 1280, 720) == (1279, 719)
    assert _unproject_point(0.5, 0.5, 1001, 501) == (500, 250)


def test_unproject_rejects_out_of_range_normalized_coords() -> None:
    with pytest.raises(ValueError, match="normalized"):
        _unproject_point(1.05, 0.2, 800, 600)


def test_hit_test_prefers_highest_z_index() -> None:
    bg = ElementBox("backdrop", 0, 0, 500, 500, z_index=0)
    modal_btn = ElementBox("modal-ok", 100, 100, 200, 150, z_index=10)
    assert _hit_test([bg, modal_btn], 150, 125) == modal_btn


def test_hit_test_tie_breaks_to_smallest_containing_box() -> None:
    container = ElementBox("card", 0, 0, 300, 300, z_index=1)
    button = ElementBox("cta", 40, 40, 120, 80, z_index=1)
    assert _hit_test([container, button], 60, 60) == button


def test_hit_test_returns_none_when_point_misses_all_elements() -> None:
    button = ElementBox("cta", 10, 10, 40, 40)
    assert _hit_test([button], 100, 100) is None


def test_hit_test_boundary_inclusive_and_deterministic() -> None:
    a = ElementBox("a", 0, 0, 50, 50, z_index=2)
    b = ElementBox("b", 0, 0, 50, 50, z_index=2)
    assert _hit_test([b, a], 50, 50) == a
