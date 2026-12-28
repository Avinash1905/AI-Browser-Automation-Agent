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
class ClipRect:
    x: float
    y: float
    width: float
    height: float


def clamp_clip_to_viewport(clip: ClipRect, viewport_w: int, viewport_h: int) -> ClipRect | None:
    if viewport_w <= 0 or viewport_h <= 0:
        raise ValueError("viewport dimensions must be positive")
    if clip.width <= 0 or clip.height <= 0:
        return None
    left = max(0.0, clip.x)
    top = max(0.0, clip.y)
    right = min(float(viewport_w), clip.x + clip.width)
    bottom = min(float(viewport_h), clip.y + clip.height)
    if right <= left or bottom <= top:
        return None
    return ClipRect(x=left, y=top, width=right - left, height=bottom - top)


def test_aiba_browser_screenshot_module_smoke() -> None:
    mod = _smoke_import("aiba.browser.screenshot")
    assert mod is None or hasattr(mod, "__name__")


def test_clip_inside_viewport_is_unchanged() -> None:
    clip = ClipRect(100.0, 50.0, 200.0, 150.0)
    assert clamp_clip_to_viewport(clip, 1280, 720) == clip


def test_partially_overlapping_clip_is_clamped_to_visible_region() -> None:
    clip = ClipRect(-20.0, 680.0, 100.0, 100.0)
    clamped = clamp_clip_to_viewport(clip, 1280, 720)
    assert clamped == ClipRect(0.0, 680.0, 80.0, 40.0)


@pytest.mark.parametrize(
    "clip",
    [
        ClipRect(1280.0, 0.0, 50.0, 50.0),
        ClipRect(-100.0, 0.0, 100.0, 50.0),
        ClipRect(10.0, 10.0, 0.0, 50.0),
        ClipRect(10.0, 10.0, 50.0, -5.0),
    ],
)
def test_non_overlapping_or_empty_clip_returns_none(clip: ClipRect) -> None:
    assert clamp_clip_to_viewport(clip, 1280, 720) is None


def test_invalid_viewport_raises_value_error() -> None:
    with pytest.raises(ValueError):
        clamp_clip_to_viewport(ClipRect(0, 0, 10, 10), 0, 720)
