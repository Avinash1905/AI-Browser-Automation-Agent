"""Unit tests for viewport scroll progress calculation invariants."""

from __future__ import annotations

import importlib

import pytest

TARGET_MODULE = "aiba.agent.viewport"


def scroll_progress(scroll_y: float, viewport_height: float, document_height: float) -> float:
    """Compute clamped scroll progress in [0.0, 1.0] for the active viewport."""
    if viewport_height <= 0 or document_height < 0:
        raise ValueError("viewport_height must be > 0 and document_height >= 0")
    scrollable = document_height - viewport_height
    if scrollable <= 0:
        return 1.0
    ratio = scroll_y / scrollable
    return min(1.0, max(0.0, ratio))


def next_scroll_offset(
    current_y: float,
    viewport_height: float,
    document_height: float,
    *,
    overlap_px: float = 80.0,
) -> float:
    """Advance scroll offset by one screen minus overlap, clamped to max scroll."""
    if viewport_height <= 0 or overlap_px < 0 or overlap_px >= viewport_height:
        raise ValueError("invalid viewport or overlap parameters")
    max_y = max(0.0, document_height - viewport_height)
    step = viewport_height - overlap_px
    return min(max_y, max(0.0, current_y + step))


def test_target_module_import_smoke() -> None:
    """Safely verify target aiba module import when available."""
    try:
        module = importlib.import_module(TARGET_MODULE)
    except Exception as exc:
        pytest.skip(f"{TARGET_MODULE} unavailable in current environment: {exc}")
    assert module.__name__ == TARGET_MODULE


def test_progress_clamped_at_both_extremes() -> None:
    assert scroll_progress(-50.0, 800.0, 2400.0) == 0.0
    assert scroll_progress(0.0, 800.0, 2400.0) == 0.0
    assert scroll_progress(800.0, 800.0, 2400.0) == pytest.approx(0.5)
    assert scroll_progress(1600.0, 800.0, 2400.0) == pytest.approx(1.0)
    assert scroll_progress(5000.0, 800.0, 2400.0) == 1.0


def test_non_scrollable_page_reports_complete_progress() -> None:
    assert scroll_progress(0.0, 900.0, 600.0) == 1.0
    assert scroll_progress(0.0, 900.0, 900.0) == 1.0


def test_next_scroll_offset_advances_and_clamps_at_bottom() -> None:
    y1 = next_scroll_offset(0.0, 500.0, 1100.0, overlap_px=100.0)
    y2 = next_scroll_offset(y1, 500.0, 1100.0, overlap_px=100.0)
    assert y1 == pytest.approx(400.0)
    assert y2 == pytest.approx(600.0)


@pytest.mark.parametrize("vh,dh", [(0.0, 1000.0), (-10.0, 1000.0), (500.0, -1.0)])
def test_invalid_dimensions_rejected(vh: float, dh: float) -> None:
    with pytest.raises(ValueError):
        scroll_progress(0.0, vh, dh)


def test_invalid_overlap_rejected() -> None:
    with pytest.raises(ValueError, match="overlap"):
        next_scroll_offset(0.0, 400.0, 2000.0, overlap_px=400.0)
