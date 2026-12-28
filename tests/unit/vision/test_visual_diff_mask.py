from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest


@dataclass(frozen=True)
class MaskRegion:
    x1: int
    y1: int
    x2: int
    y2: int

    def contains(self, x: int, y: int) -> bool:
        return self.x1 <= x < self.x2 and self.y1 <= y < self.y2


def _masked_diff_ratio(
    before: list[list[int]],
    after: list[list[int]],
    masks: list[MaskRegion],
    channel_tolerance: int = 0,
) -> float:
    if len(before) != len(after) or any(len(r1) != len(r2) for r1, r2 in zip(before, after)):
        raise ValueError("frame dimensions must match")
    total = 0
    changed = 0
    for y, (row_a, row_b) in enumerate(zip(before, after)):
        for x, (px_a, px_b) in enumerate(zip(row_a, row_b)):
            if any(m.contains(x, y) for m in masks):
                continue
            total += 1
            if abs(px_a - px_b) > channel_tolerance:
                changed += 1
    return 0.0 if total == 0 else changed / total


def test_aiba_diff_mask_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.vision.diff_mask")
    except ImportError:
        pytest.skip("aiba.vision.diff_mask is not installed in this environment")
    assert mod is not None


def test_identical_frames_report_zero_diff() -> None:
    frame = [[10, 20], [30, 40]]
    assert _masked_diff_ratio(frame, frame, masks=[]) == 0.0


def test_masked_dynamic_region_is_ignored() -> None:
    before = [[0, 0, 0], [0, 10, 0]]
    after = [[0, 0, 0], [0, 255, 0]]
    assert _masked_diff_ratio(before, after, masks=[]) == pytest.approx(1 / 6)
    assert _masked_diff_ratio(before, after, masks=[MaskRegion(1, 1, 2, 2)]) == 0.0


def test_channel_tolerance_suppresses_minor_antialiasing_jitter() -> None:
    before = [[100, 100], [100, 100]]
    after = [[102, 98], [101, 120]]
    assert _masked_diff_ratio(before, after, masks=[], channel_tolerance=3) == pytest.approx(0.25)


def test_fully_masked_frame_returns_zero_without_division_error() -> None:
    before = [[0, 0], [0, 0]]
    after = [[255, 255], [255, 255]]
    assert _masked_diff_ratio(before, after, masks=[MaskRegion(0, 0, 2, 2)]) == 0.0


def test_diff_ratio_is_symmetric_and_bounded() -> None:
    before = [[10, 50], [90, 130]]
    after = [[10, 200], [90, 250]]
    ab = _masked_diff_ratio(before, after, masks=[])
    ba = _masked_diff_ratio(after, before, masks=[])
    assert ab == pytest.approx(ba)
    assert 0.0 <= ab <= 1.0


def test_mismatched_dimensions_raise_value_error() -> None:
    with pytest.raises(ValueError, match="dimensions"):
        _masked_diff_ratio([[0, 0]], [[0]], masks=[])
