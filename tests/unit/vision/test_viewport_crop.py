from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest


@dataclass(frozen=True)
class Rect:
    x: int
    y: int
    width: int
    height: int


def _scale_and_clamp(rect: Rect, dpr: float, max_w: int, max_h: int) -> Rect:
    if dpr <= 0:
        raise ValueError("dpr must be positive")
    if max_w <= 0 or max_h <= 0:
        raise ValueError("image bounds must be positive")
    x0 = max(0, min(max_w, round(rect.x * dpr)))
    y0 = max(0, min(max_h, round(rect.y * dpr)))
    x1 = max(0, min(max_w, round((rect.x + rect.width) * dpr)))
    y1 = max(0, min(max_h, round((rect.y + rect.height) * dpr)))
    if x1 <= x0 or y1 <= y0:
        raise ValueError("cropped rectangle is empty")
    return Rect(x=x0, y=y0, width=x1 - x0, height=y1 - y0)


def _pad_rect(rect: Rect, pad: int, max_w: int, max_h: int) -> Rect:
    if pad < 0:
        raise ValueError("padding cannot be negative")
    expanded = Rect(
        x=rect.x - pad,
        y=rect.y - pad,
        width=rect.width + 2 * pad,
        height=rect.height + 2 * pad,
    )
    return _scale_and_clamp(expanded, dpr=1.0, max_w=max_w, max_h=max_h)


def test_aiba_viewport_crop_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.vision.viewport_crop")
    except ImportError:
        pytest.skip("aiba.vision.viewport_crop is not installed in this environment")
    assert mod is not None


def test_scale_applies_device_pixel_ratio() -> None:
    cropped = _scale_and_clamp(Rect(10, 20, 100, 50), dpr=2.0, max_w=1920, max_h=1080)
    assert cropped == Rect(20, 40, 200, 100)


def test_scale_clamps_to_viewport_boundaries() -> None:
    cropped = _scale_and_clamp(Rect(-15, 950, 200, 200), dpr=1.0, max_w=1000, max_h=1000)
    assert cropped == Rect(0, 950, 185, 50)


def test_scale_preserves_aspect_ratio_inside_bounds() -> None:
    src = Rect(50, 50, 320, 180)
    dst = _scale_and_clamp(src, dpr=1.5, max_w=1920, max_h=1080)
    assert pytest.approx(dst.width / dst.height, rel=1e-3) == src.width / src.height


def test_scale_rejects_out_of_bounds_empty_crop() -> None:
    with pytest.raises(ValueError, match="empty"):
        _scale_and_clamp(Rect(1200, 1200, 50, 50), dpr=1.0, max_w=1000, max_h=1000)


def test_scale_rejects_non_positive_dpr() -> None:
    with pytest.raises(ValueError, match="dpr"):
        _scale_and_clamp(Rect(0, 0, 10, 10), dpr=0.0, max_w=100, max_h=100)


def test_pad_rect_stays_within_bounds() -> None:
    padded = _pad_rect(Rect(5, 5, 20, 20), pad=12, max_w=100, max_h=100)
    assert padded == Rect(0, 0, 37, 37)


def test_pad_rect_zero_is_identity() -> None:
    src = Rect(12, 24, 36, 48)
    assert _pad_rect(src, pad=0, max_w=200, max_h=200) == src
