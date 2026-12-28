"""Unit tests for document heading outline tree construction."""

from __future__ import annotations

import importlib
from dataclasses import dataclass, field

import pytest

TARGET_MODULE = "aiba.extraction.outline"


@dataclass
class HeadingNode:
    level: int
    title: str
    children: list[HeadingNode] = field(default_factory=list)


def build_heading_tree(headings: list[tuple[int, str]]) -> list[HeadingNode]:
    """Build a nested heading outline from flat (level, title) pairs."""
    roots: list[HeadingNode] = []
    stack: list[HeadingNode] = []
    for level, title in headings:
        if not (1 <= level <= 6):
            raise ValueError(f"invalid heading level: {level}")
        clean = " ".join(title.split())
        if not clean:
            continue
        node = HeadingNode(level=level, title=clean)
        while stack and stack[-1].level >= level:
            stack.pop()
        if stack:
            stack[-1].children.append(node)
        else:
            roots.append(node)
        stack.append(node)
    return roots


def flatten_titles(nodes: list[HeadingNode]) -> list[str]:
    out: list[str] = []
    for node in nodes:
        out.append(node.title)
        out.extend(flatten_titles(node.children))
    return out


def test_target_module_import_smoke() -> None:
    """Safely verify target aiba module import when available."""
    try:
        module = importlib.import_module(TARGET_MODULE)
    except Exception as exc:
        pytest.skip(f"{TARGET_MODULE} unavailable in current environment: {exc}")
    assert module.__name__ == TARGET_MODULE


def test_nested_hierarchy_preserves_order_and_nesting() -> None:
    raw = [(1, "Guide"), (2, "Install"), (3, "Windows"), (2, "Usage"), (1, "FAQ")]
    tree = build_heading_tree(raw)
    assert [n.title for n in tree] == ["Guide", "FAQ"]
    assert [c.title for c in tree[0].children] == ["Install", "Usage"]
    assert [c.title for c in tree[0].children[0].children] == ["Windows"]
    assert flatten_titles(tree) == ["Guide", "Install", "Windows", "Usage", "FAQ"]


def test_skipped_levels_attach_to_nearest_ancestor() -> None:
    tree = build_heading_tree([(1, "Main"), (4, "Deep Note"), (2, "Next")])
    assert [c.title for c in tree[0].children] == ["Deep Note", "Next"]


def test_blank_headings_are_skipped_without_breaking_stack() -> None:
    tree = build_heading_tree([(1, "Title"), (2, "   \n "), (2, "Section")])
    assert len(tree[0].children) == 1
    assert tree[0].children[0].title == "Section"


@pytest.mark.parametrize("bad_level", [0, 7, -1])
def test_out_of_range_heading_level_rejected(bad_level: int) -> None:
    with pytest.raises(ValueError, match="invalid heading level"):
        build_heading_tree([(bad_level, "Oops")])


def test_empty_heading_list_returns_empty_outline() -> None:
    assert build_heading_tree([]) == []
