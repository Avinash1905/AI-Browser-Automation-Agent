from __future__ import annotations

import importlib
import math
from dataclasses import dataclass

import pytest


@dataclass(frozen=True)
class AnchorPoint:
    x: float
    y: float


def normalized_drift(old: AnchorPoint, new: AnchorPoint, viewport_w: float, viewport_h: float) -> float:
    if viewport_w <= 0 or viewport_h <= 0:
        raise ValueError("viewport dimensions must be positive")
    dx = new.x - old.x
    dy = new.y - old.y
    diagonal = math.hypot(viewport_w, viewport_h)
    return math.hypot(dx, dy) / diagonal


def is_within_drift_budget(
    old: AnchorPoint,
    new: AnchorPoint,
    viewport_w: float = 1280.0,
    viewport_h: float = 720.0,
    max_ratio: float = 0.25,
) -> bool:
    return normalized_drift(old, new, viewport_w, viewport_h) <= max_ratio


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.dom.self_healing")
    except ImportError:
        pytest.skip("aiba.dom.self_healing is not importable in this environment")
    assert mod is not None


def test_zero_drift_for_unchanged_anchor() -> None:
    p = AnchorPoint(320.0, 240.0)
    assert normalized_drift(p, p, 1280.0, 720.0) == 0.0
    assert is_within_drift_budget(p, p) is True


def test_small_layout_shift_passes_while_cross_page_jump_fails() -> None:
    origin = AnchorPoint(100.0, 100.0)
    slight = AnchorPoint(140.0, 130.0)
    far = AnchorPoint(1100.0, 650.0)
    assert is_within_drift_budget(origin, slight, max_ratio=0.10) is True
    assert is_within_drift_budget(origin, far, max_ratio=0.25) is False


def test_drift_is_symmetric_and_scale_invariant() -> None:
    a, b = AnchorPoint(0.0, 0.0), AnchorPoint(100.0, 100.0)
    assert normalized_drift(a, b, 1000.0, 1000.0) == pytest.approx(normalized_drift(b, a, 1000.0, 1000.0))
    scaled = normalized_drift(AnchorPoint(0.0, 0.0), AnchorPoint(200.0, 200.0), 2000.0, 2000.0)
    assert normalized_drift(a, b, 1000.0, 1000.0) == pytest.approx(scaled)


def test_invalid_viewport_dimensions_raise() -> None:
    with pytest.raises(ValueError, match="positive"):
        normalized_drift(AnchorPoint(0, 0), AnchorPoint(1, 1), 0, 720)
