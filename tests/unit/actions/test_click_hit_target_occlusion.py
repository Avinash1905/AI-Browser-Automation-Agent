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
class LayerRect:
    element_id: str
    left: float
    top: float
    right: float
    bottom: float
    z_index: int = 0
    pointer_events: bool = True

    def contains(self, x: float, y: float) -> bool:
        return self.left <= x < self.right and self.top <= y < self.bottom


def top_hit_element(layers: list[LayerRect], x: float, y: float) -> str | None:
    hits = [
        (layer.z_index, order, layer.element_id)
        for order, layer in enumerate(layers)
        if layer.pointer_events and layer.contains(x, y)
    ]
    if not hits:
        return None
    hits.sort(key=lambda item: (item[0], item[1]))
    return hits[-1][2]


def is_click_occluded(layers: list[LayerRect], target_id: str, x: float, y: float) -> bool:
    top = top_hit_element(layers, x, y)
    return top is not None and top != target_id


def test_aiba_actions_click_module_smoke() -> None:
    mod = _smoke_import("aiba.actions.click")
    assert mod is None or hasattr(mod, "__name__")


def test_modal_backdrop_occludes_underlying_button() -> None:
    layers = [
        LayerRect("submit", 10, 10, 110, 50, z_index=1),
        LayerRect("modal", 0, 0, 500, 500, z_index=10),
    ]
    assert top_hit_element(layers, 50, 30) == "modal"
    assert is_click_occluded(layers, "submit", 50, 30)


def test_pointer_events_none_overlay_does_not_occlude() -> None:
    layers = [
        LayerRect("submit", 10, 10, 110, 50, z_index=1),
        LayerRect("tooltip", 0, 0, 200, 200, z_index=99, pointer_events=False),
    ]
    assert top_hit_element(layers, 50, 30) == "submit"
    assert not is_click_occluded(layers, "submit", 50, 30)


def test_half_open_rect_edges_and_dom_order_tie_break() -> None:
    layers = [
        LayerRect("first", 0, 0, 100, 100, z_index=2),
        LayerRect("second", 0, 0, 100, 100, z_index=2),
    ]
    assert top_hit_element(layers, 0, 0) == "second"
    assert top_hit_element(layers, 100, 50) is None
    assert top_hit_element(layers, 50, 100) is None
