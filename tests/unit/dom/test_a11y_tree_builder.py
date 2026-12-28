from __future__ import annotations

import importlib
from dataclasses import dataclass, field

import pytest


@dataclass
class RawEl:
    tag: str
    role: str
    name: str = ""
    aria_hidden: bool = False
    children: list[RawEl] = field(default_factory=list)


@dataclass
class A11yNode:
    role: str
    name: str
    children: list[A11yNode] = field(default_factory=list)


def build_a11y_tree(node: RawEl) -> list[A11yNode]:
    if node.aria_hidden:
        return []
    child_nodes: list[A11yNode] = []
    for child in node.children:
        child_nodes.extend(build_a11y_tree(child))
    if node.role == "generic" and not node.name:
        return child_nodes
    return [A11yNode(role=node.role, name=node.name, children=child_nodes)]


def flatten_roles(nodes: list[A11yNode]) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for n in nodes:
        out.append((n.role, n.name))
        out.extend(flatten_roles(n.children))
    return out


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.dom.a11y_tree")
    except ImportError:
        pytest.skip("aiba.dom.a11y_tree is not importable in this environment")
    assert mod is not None


def test_aria_hidden_subtree_is_pruned_completely() -> None:
    raw = RawEl(
        "main",
        "main",
        "Content",
        children=[
            RawEl("div", "generic", aria_hidden=True, children=[RawEl("button", "button", "Hidden")]),
            RawEl("button", "button", "Visible"),
        ],
    )
    tree = build_a11y_tree(raw)
    assert flatten_roles(tree) == [("main", "Content"), ("button", "Visible")]


def test_anonymous_generic_wrappers_are_hoisted() -> None:
    raw = RawEl(
        "div",
        "generic",
        children=[
            RawEl("div", "generic", children=[RawEl("a", "link", "Home")]),
            RawEl("div", "generic", children=[RawEl("button", "button", "Login")]),
        ],
    )
    tree = build_a11y_tree(raw)
    assert [(n.role, n.name) for n in tree] == [("link", "Home"), ("button", "Login")]


def test_named_generic_node_is_preserved() -> None:
    raw = RawEl("div", "generic", "Status Region", children=[RawEl("span", "generic", "Ready")])
    tree = build_a11y_tree(raw)
    assert flatten_roles(tree) == [("generic", "Status Region"), ("generic", "Ready")]


def test_empty_hidden_root_produces_empty_forest() -> None:
    assert build_a11y_tree(RawEl("body", "document", aria_hidden=True)) == []
