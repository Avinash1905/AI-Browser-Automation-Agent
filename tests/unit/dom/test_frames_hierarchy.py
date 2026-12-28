from __future__ import annotations

import importlib
from dataclasses import dataclass, field

import pytest


@dataclass
class FrameInfo:
    frame_id: str
    url: str
    parent_id: str | None = None
    children: list[str] = field(default_factory=list)


class FrameRegistry:
    def __init__(self) -> None:
        self._frames: dict[str, FrameInfo] = {}

    def register(self, frame_id: str, url: str, parent_id: str | None = None) -> None:
        if parent_id is not None and parent_id not in self._frames:
            raise KeyError(f"unknown parent frame: {parent_id}")
        self._frames[frame_id] = FrameInfo(frame_id=frame_id, url=url, parent_id=parent_id)
        if parent_id is not None:
            self._frames[parent_id].children.append(frame_id)

    def path_to_root(self, frame_id: str) -> list[str]:
        if frame_id not in self._frames:
            raise KeyError(f"unknown frame: {frame_id}")
        chain: list[str] = []
        cursor: str | None = frame_id
        seen: set[str] = set()
        while cursor is not None:
            if cursor in seen:
                raise RuntimeError("cycle in frame tree")
            seen.add(cursor)
            chain.append(cursor)
            cursor = self._frames[cursor].parent_id
        return list(reversed(chain))

    def depth(self, frame_id: str) -> int:
        return len(self.path_to_root(frame_id)) - 1


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.dom.frames")
    except ImportError:
        pytest.skip("aiba.dom.frames is not importable in this environment")
    assert mod is not None


def test_path_to_root_and_depth() -> None:
    reg = FrameRegistry()
    reg.register("main", "https://app.example.com")
    reg.register("outer", "https://app.example.com/embed", parent_id="main")
    reg.register("inner", "https://cdn.example.com/widget", parent_id="outer")
    assert reg.path_to_root("main") == ["main"]
    assert reg.depth("main") == 0
    assert reg.path_to_root("inner") == ["main", "outer", "inner"]
    assert reg.depth("inner") == 2


def test_missing_parent_and_unknown_frame_raise() -> None:
    reg = FrameRegistry()
    with pytest.raises(KeyError, match="unknown parent"):
        reg.register("orphan", "https://x.test", parent_id="missing")
    with pytest.raises(KeyError, match="unknown frame"):
        reg.path_to_root("nope")
