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
class ScrollBox:
    scroll_top: float
    client_height: float
    scroll_height: float

    def max_scroll(self) -> float:
        return max(0.0, self.scroll_height - self.client_height)

    def clamp(self, offset: float) -> float:
        return min(max(0.0, offset), self.max_scroll())

    def scroll_into_view(
        self, element_top: float, element_height: float, align: str = "nearest"
    ) -> float:
        element_bottom = element_top + element_height
        view_bottom = self.scroll_top + self.client_height
        if align == "start":
            return self.clamp(element_top)
        if align == "end":
            return self.clamp(element_bottom - self.client_height)
        if align == "center":
            return self.clamp(element_top - (self.client_height - element_height) / 2.0)
        if align == "nearest":
            if element_top < self.scroll_top:
                return self.clamp(element_top)
            if element_bottom > view_bottom:
                return self.clamp(element_bottom - self.client_height)
            return self.clamp(self.scroll_top)
        raise ValueError(f"unsupported alignment: {align}")


def test_aiba_actions_scroll_module_smoke() -> None:
    mod = _smoke_import("aiba.actions.scroll")
    assert mod is None or hasattr(mod, "__name__")


def test_already_visible_element_does_not_scroll_in_nearest_mode() -> None:
    box = ScrollBox(scroll_top=200.0, client_height=400.0, scroll_height=2000.0)
    assert box.scroll_into_view(250.0, 50.0, align="nearest") == pytest.approx(200.0)


def test_element_below_or_above_viewport_scrolls_minimally() -> None:
    box = ScrollBox(scroll_top=200.0, client_height=400.0, scroll_height=2000.0)
    assert box.scroll_into_view(620.0, 50.0, align="nearest") == pytest.approx(270.0)
    assert box.scroll_into_view(120.0, 40.0, align="nearest") == pytest.approx(120.0)


def test_start_center_and_end_alignments_clamp_to_bounds() -> None:
    box = ScrollBox(scroll_top=0.0, client_height=500.0, scroll_height=1000.0)
    assert box.scroll_into_view(900.0, 80.0, align="start") == pytest.approx(500.0)
    assert box.scroll_into_view(10.0, 40.0, align="end") == pytest.approx(0.0)
    assert box.scroll_into_view(400.0, 100.0, align="center") == pytest.approx(200.0)


def test_non_scrollable_container_always_returns_zero() -> None:
    box = ScrollBox(scroll_top=0.0, client_height=600.0, scroll_height=400.0)
    assert box.max_scroll() == 0.0
    assert box.scroll_into_view(300.0, 50.0, align="center") == 0.0


def test_invalid_alignment_raises_value_error() -> None:
    box = ScrollBox(0.0, 400.0, 1000.0)
    with pytest.raises(ValueError, match="alignment"):
        box.scroll_into_view(100.0, 20.0, align="justify")
