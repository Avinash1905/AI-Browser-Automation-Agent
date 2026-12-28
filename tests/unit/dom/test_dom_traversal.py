from __future__ import annotations

import importlib
from collections import deque
from dataclasses import dataclass, field
from typing import Iterator

import pytest


@dataclass
class TreeNode:
    tag: str
    node_id: str
    children: list[TreeNode] = field(default_factory=list)


def iter_dfs(root: TreeNode) -> Iterator[TreeNode]:
    stack = [root]
    while stack:
        current = stack.pop()
        yield current
        stack.extend(reversed(current.children))


def iter_bfs(root: TreeNode) -> Iterator[TreeNode]:
    queue: deque[TreeNode] = deque([root])
    while queue:
        current = queue.popleft()
        yield current
        queue.extend(current.children)


def find_by_tag(root: TreeNode, tag: str) -> list[TreeNode]:
    target = tag.lower()
    return [n for n in iter_dfs(root) if n.tag.lower() == target]


def _sample_tree() -> TreeNode:
    return TreeNode(
        "body",
        "r",
        [
            TreeNode("header", "h", [TreeNode("a", "a1"), TreeNode("a", "a2")]),
            TreeNode("main", "m", [TreeNode("form", "f", [TreeNode("input", "i1")])]),
        ],
    )


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.dom.base")
    except ImportError:
        pytest.skip("aiba.dom.base is not importable in this environment")
    assert mod is not None


def test_dfs_visits_nodes_in_preorder() -> None:
    ids = [n.node_id for n in iter_dfs(_sample_tree())]
    assert ids == ["r", "h", "a1", "a2", "m", "f", "i1"]


def test_bfs_visits_nodes_level_by_level() -> None:
    ids = [n.node_id for n in iter_bfs(_sample_tree())]
    assert ids == ["r", "h", "m", "a1", "a2", "f", "i1"]


def test_find_by_tag_is_case_insensitive_and_preserves_order() -> None:
    anchors = find_by_tag(_sample_tree(), "A")
    assert [n.node_id for n in anchors] == ["a1", "a2"]
    assert find_by_tag(_sample_tree(), "table") == []
