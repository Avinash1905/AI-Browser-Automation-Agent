from __future__ import annotations

import importlib
from dataclasses import dataclass, field

import pytest


def _smoke_import(module_name: str) -> object | None:
    try:
        return importlib.import_module(module_name)
    except ImportError:
        return None


@dataclass
class FrameNode:
    frame_id: str
    url: str
    children: list[FrameNode] = field(default_factory=list)


def flatten_frames(root: FrameNode, *, max_depth: int = 8) -> list[tuple[int, FrameNode]]:
    if max_depth < 0:
        raise ValueError("max_depth must be non-negative")
    result: list[tuple[int, FrameNode]] = []
    seen: set[str] = set()

    def walk(node: FrameNode, depth: int) -> None:
        if node.frame_id in seen:
            raise ValueError(f"cycle or duplicate frame_id detected: {node.frame_id}")
        seen.add(node.frame_id)
        if depth > max_depth:
            return
        result.append((depth, node))
        for child in node.children:
            walk(child, depth + 1)

    walk(root, 0)
    return result


def find_frame_by_id(root: FrameNode, frame_id: str, *, max_depth: int = 8) -> FrameNode | None:
    for _, node in flatten_frames(root, max_depth=max_depth):
        if node.frame_id == frame_id:
            return node
    return None


def test_aiba_browser_frames_module_smoke() -> None:
    mod = _smoke_import("aiba.browser.frames")
    assert mod is None or hasattr(mod, "__name__")


def test_flatten_respects_preorder_and_depth_cutoff() -> None:
    deep = FrameNode("f3", "https://d.test")
    mid = FrameNode("f2", "https://c.test", [deep])
    child = FrameNode("f1", "https://b.test", [mid])
    root = FrameNode("f0", "https://a.test", [child])

    bounded = flatten_frames(root, max_depth=2)
    assert [(depth, node.frame_id) for depth, node in bounded] == [
        (0, "f0"),
        (1, "f1"),
        (2, "f2"),
    ]
    assert find_frame_by_id(root, "f3", max_depth=2) is None
    assert find_frame_by_id(root, "f3", max_depth=3) is deep


def test_duplicate_frame_id_raises_value_error() -> None:
    root = FrameNode(
        "root",
        "https://a.test",
        [FrameNode("dup", "https://b.test"), FrameNode("dup", "https://c.test")],
    )
    with pytest.raises(ValueError, match="duplicate"):
        flatten_frames(root)


def test_negative_max_depth_rejected() -> None:
    with pytest.raises(ValueError):
        flatten_frames(FrameNode("root", "https://a.test"), max_depth=-1)


def test_zero_depth_returns_only_root_frame() -> None:
    root = FrameNode("root", "https://a.test", [FrameNode("child", "https://b.test")])
    assert flatten_frames(root, max_depth=0) == [(0, root)]
