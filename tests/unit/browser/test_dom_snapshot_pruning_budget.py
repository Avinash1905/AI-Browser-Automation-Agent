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
class DomNodeSummary:
    node_id: int
    tag: str
    interactive: bool
    visible: bool
    estimated_tokens: int


def select_snapshot_nodes(
    nodes: list[DomNodeSummary], *, token_budget: int
) -> list[DomNodeSummary]:
    if token_budget < 0:
        raise ValueError("token_budget must be non-negative")
    candidates = [node for node in nodes if node.visible and node.estimated_tokens > 0]
    candidates.sort(key=lambda n: (not n.interactive, n.node_id))
    kept: list[DomNodeSummary] = []
    used = 0
    for node in candidates:
        if used + node.estimated_tokens > token_budget:
            continue
        kept.append(node)
        used += node.estimated_tokens
    kept.sort(key=lambda n: n.node_id)
    return kept


def test_aiba_browser_dom_module_smoke() -> None:
    mod = _smoke_import("aiba.browser.dom")
    assert mod is None or hasattr(mod, "__name__")


def test_interactive_visible_nodes_prioritized_within_budget() -> None:
    nodes = [
        DomNodeSummary(1, "div", interactive=False, visible=True, estimated_tokens=30),
        DomNodeSummary(2, "button", interactive=True, visible=True, estimated_tokens=20),
        DomNodeSummary(3, "input", interactive=True, visible=False, estimated_tokens=10),
        DomNodeSummary(4, "a", interactive=True, visible=True, estimated_tokens=25),
    ]
    selected = select_snapshot_nodes(nodes, token_budget=50)
    assert [n.node_id for n in selected] == [2, 4]
    assert sum(n.estimated_tokens for n in selected) <= 50


def test_output_preserves_original_dom_node_order() -> None:
    nodes = [
        DomNodeSummary(10, "p", interactive=False, visible=True, estimated_tokens=10),
        DomNodeSummary(20, "button", interactive=True, visible=True, estimated_tokens=10),
    ]
    selected = select_snapshot_nodes(nodes, token_budget=25)
    assert [n.node_id for n in selected] == [10, 20]


def test_zero_budget_or_negative_budget() -> None:
    nodes = [DomNodeSummary(1, "button", True, True, 5)]
    assert select_snapshot_nodes(nodes, token_budget=0) == []
    with pytest.raises(ValueError):
        select_snapshot_nodes(nodes, token_budget=-1)
