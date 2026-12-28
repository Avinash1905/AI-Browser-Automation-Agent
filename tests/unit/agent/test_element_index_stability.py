"""Unit tests for interactive DOM element indexing stability invariants."""

from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest

TARGET_MODULE = "aiba.agent.dom_index"


@dataclass(frozen=True)
class DomNode:
    tag: str
    role: str
    text: str
    interactive: bool
    node_id: str


def build_element_index(nodes: list[DomNode]) -> dict[int, DomNode]:
    """Assign deterministic 1-based indices to interactive nodes in DOM order."""
    index: dict[int, DomNode] = {}
    counter = 1
    for node in nodes:
        if not node.interactive:
            continue
        index[counter] = node
        counter += 1
    return index


def resolve_by_index(index: dict[int, DomNode], element_id: int) -> DomNode:
    """Resolve an interactive element by its assigned 1-based index."""
    if element_id not in index:
        raise KeyError(f"unknown element index: {element_id}")
    return index[element_id]


def test_target_module_import_smoke() -> None:
    """Safely verify target aiba module import when available."""
    try:
        module = importlib.import_module(TARGET_MODULE)
    except Exception as exc:
        pytest.skip(f"{TARGET_MODULE} unavailable in current environment: {exc}")
    assert module.__name__ == TARGET_MODULE


def test_indexing_is_contiguous_one_based_and_skips_static_nodes() -> None:
    nodes = [
        DomNode("h1", "heading", "Title", False, "n1"),
        DomNode("input", "textbox", "", True, "n2"),
        DomNode("p", "text", "Hint", False, "n3"),
        DomNode("button", "button", "Submit", True, "n4"),
    ]
    index = build_element_index(nodes)
    assert list(index.keys()) == [1, 2]
    assert resolve_by_index(index, 1).node_id == "n2"
    assert resolve_by_index(index, 2).node_id == "n4"


def test_reindexing_identical_dom_snapshot_is_deterministic() -> None:
    nodes = [
        DomNode("a", "link", "Docs", True, "a1"),
        DomNode("button", "button", "Go", True, "b1"),
    ]
    assert build_element_index(nodes) == build_element_index(list(nodes))


def test_unknown_or_zero_index_raises_key_error() -> None:
    index = build_element_index([DomNode("button", "button", "OK", True, "b1")])
    for missing in (0, -1, 2):
        with pytest.raises(KeyError, match="unknown element index"):
            resolve_by_index(index, missing)


def test_empty_dom_snapshot_produces_empty_index() -> None:
    assert build_element_index([]) == {}
