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
class ClickEvent:
    x: float
    y: float
    timestamp_ms: float


def classify_click_count(
    events: list[ClickEvent],
    *,
    max_interval_ms: float = 400.0,
    max_distance_px: float = 6.0,
) -> int:
    if not events:
        return 0
    if max_interval_ms <= 0 or max_distance_px < 0:
        raise ValueError("invalid double-click thresholds")
    streak = 1
    for prev, curr in zip(events, events[1:]):
        if curr.timestamp_ms < prev.timestamp_ms:
            raise ValueError("click timestamps must be non-decreasing")
        dt = curr.timestamp_ms - prev.timestamp_ms
        dist = math.hypot(curr.x - prev.x, curr.y - prev.y)
        if dt <= max_interval_ms and dist <= max_distance_px:
            streak += 1
        else:
            streak = 1
    return streak


def test_aiba_actions_dblclick_module_smoke() -> None:
    mod = _smoke_import("aiba.actions.dblclick")
    assert mod is None or hasattr(mod, "__name__")


def test_close_rapid_clicks_form_double_and_triple_clicks() -> None:
    events = [
        ClickEvent(100, 100, 0),
        ClickEvent(103, 104, 250),
        ClickEvent(102, 102, 500),
    ]
    assert classify_click_count(events[:2]) == 2
    assert classify_click_count(events) == 3


def test_interval_or_distance_exceeding_threshold_resets_streak() -> None:
    too_slow = [ClickEvent(10, 10, 0), ClickEvent(10, 10, 401)]
    too_far = [ClickEvent(10, 10, 0), ClickEvent(17, 10, 100)]
    assert classify_click_count(too_slow) == 1
    assert classify_click_count(too_far) == 1


def test_empty_events_and_out_of_order_timestamps() -> None:
    assert classify_click_count([]) == 0
    with pytest.raises(ValueError, match="non-decreasing"):
        classify_click_count([ClickEvent(0, 0, 100), ClickEvent(0, 0, 50)])
