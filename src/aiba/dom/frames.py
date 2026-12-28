"""Tracker for nested iframes and shadow-DOM boundaries."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from enum import Enum

from aiba.core.exceptions import FrameNotFoundError
from aiba.core.utils import is_same_origin, resolve_url
from aiba.dom.base import DomNode, NodeType


class BoundaryKind(str, Enum):
    """Types of DOM encapsulation boundaries tracked across a page."""

    DOCUMENT = "document"
    IFRAME = "iframe"
    SHADOW_ROOT = "shadow_root"


@dataclass(slots=True)
class FrameInfo:
    """Metadata describing a tracked document, iframe, or shadow root."""

    frame_id: str
    kind: BoundaryKind
    path: tuple[str, ...]
    url: str = ""
    name: str = ""
    title: str = ""
    same_origin: bool = True
    mode: str = "open"
    parent_id: str | None = None
    root_node: DomNode | None = field(default=None, repr=False)
    children: list[str] = field(default_factory=list)

    @property
    def depth(self) -> int:
        return len(self.path)

    @property
    def path_string(self) -> str:
        return " > ".join(self.path) if self.path else "main"


class FrameTracker:
    """Track nested iframe and shadow-DOM trees within a top-level page."""

    def __init__(self, root_url: str = "") -> None:
        self.root_url = root_url
        self._frames: dict[str, FrameInfo] = {}
        self._by_path: dict[tuple[str, ...], str] = {}
        self._register_root()

    def _register_root(self) -> None:
        main = FrameInfo(
            frame_id="main",
            kind=BoundaryKind.DOCUMENT,
            path=(),
            url=self.root_url,
            name="main",
            same_origin=True,
        )
        self._frames["main"] = main
        self._by_path[()] = "main"

    def register_iframe(
        self,
        frame_id: str,
        *,
        src: str = "",
        name: str = "",
        title: str = "",
        parent_id: str = "main",
        root_node: DomNode | None = None,
    ) -> FrameInfo:
        """Register an iframe under ``parent_id`` and compute its origin status."""
        parent = self.get_frame(parent_id)
        resolved = resolve_url(parent.url or self.root_url, src) if (src and (parent.url or self.root_url)) else src
        same_origin = True
        if resolved and self.root_url:
            same_origin = is_same_origin(self.root_url, resolved)
        label = name or frame_id
        path = (*parent.path, f"iframe:{label}")
        info = FrameInfo(
            frame_id=frame_id,
            kind=BoundaryKind.IFRAME,
            path=path,
            url=resolved,
            name=name,
            title=title,
            same_origin=same_origin,
            parent_id=parent_id,
            root_node=root_node,
        )
        self._frames[frame_id] = info
        self._by_path[path] = frame_id
        if frame_id not in parent.children:
            parent.children.append(frame_id)
        if root_node is not None:
            self._stamp_frame_path(root_node, path)
        return info

    def register_shadow_root(
        self,
        shadow_id: str,
        host_node: DomNode,
        shadow_root: DomNode,
        *,
        mode: str = "open",
        parent_id: str = "main",
    ) -> FrameInfo:
        """Attach and index a shadow root hosted by ``host_node``."""
        parent = self.get_frame(parent_id)
        host_label = host_node.id_attr or f"{host_node.tag}#{host_node.node_id}"
        path = (*parent.path, f"shadow:{host_label}")
        shadow_root.node_type = NodeType.SHADOW_ROOT
        host_node.shadow_root = shadow_root
        info = FrameInfo(
            frame_id=shadow_id,
            kind=BoundaryKind.SHADOW_ROOT,
            path=path,
            url=parent.url,
            name=host_label,
            same_origin=parent.same_origin,
            mode=mode,
            parent_id=parent_id,
            root_node=shadow_root,
        )
        self._frames[shadow_id] = info
        self._by_path[path] = shadow_id
        if shadow_id not in parent.children:
            parent.children.append(shadow_id)
        self._stamp_frame_path(shadow_root, path)
        return info

    def _stamp_frame_path(self, node: DomNode, path: tuple[str, ...]) -> None:
        node.frame_path = path
        for child in node.children:
            self._stamp_frame_path(child, path)

    def discover_from_dom(self, root: DomNode, *, parent_id: str = "main") -> list[FrameInfo]:
        """Scan a parsed DOM tree to auto-register embedded ``<iframe>`` and shadow roots."""
        discovered: list[FrameInfo] = []
        counter = 0
        for node in root.iter_elements(include_shadow=False):
            if node.tag == "iframe":
                counter += 1
                frame_id = node.id_attr or node.attributes.get("name") or f"{parent_id}_iframe_{counter}"
                if frame_id not in self._frames:
                    info = self.register_iframe(
                        frame_id,
                        src=node.attributes.get("src", ""),
                        name=node.attributes.get("name", ""),
                        title=node.attributes.get("title", ""),
                        parent_id=parent_id,
                    )
                    discovered.append(info)
            if node.shadow_root is not None:
                shadow_id = f"{parent_id}_shadow_{node.node_id}"
                if shadow_id not in self._frames:
                    info = self.register_shadow_root(
                        shadow_id,
                        node,
                        node.shadow_root,
                        parent_id=parent_id,
                    )
                    discovered.append(info)
                    discovered.extend(self.discover_from_dom(node.shadow_root, parent_id=shadow_id))
        return discovered

    def get_frame(self, frame_id: str) -> FrameInfo:
        frame = self._frames.get(frame_id)
        if frame is None:
            raise FrameNotFoundError(
                f"Frame {frame_id!r} is not registered.",
                context={"frame_id": frame_id},
            )
        return frame

    def get_by_path(self, path: tuple[str, ...]) -> FrameInfo | None:
        frame_id = self._by_path.get(path)
        return self._frames.get(frame_id) if frame_id is not None else None

    def list_frames(self, *, kind: BoundaryKind | None = None, same_origin_only: bool = False) -> list[FrameInfo]:
        result = list(self._frames.values())
        if kind is not None:
            result = [frame for frame in result if frame.kind is kind]
        if same_origin_only:
            result = [frame for frame in result if frame.same_origin]
        return result

    def iter_tree(self, frame_id: str = "main") -> Iterator[FrameInfo]:
        """Yield tracked boundaries in depth-first traversal order."""
        current = self.get_frame(frame_id)
        yield current
        for child_id in current.children:
            yield from self.iter_tree(child_id)

    def remove_frame(self, frame_id: str) -> int:
        """Remove ``frame_id`` and its descendants; return number removed."""
        if frame_id == "main":
            raise FrameNotFoundError("Cannot remove the main document frame.")
        target = self.get_frame(frame_id)
        removed = 0
        for child_id in list(target.children):
            removed += self.remove_frame(child_id)
        if target.parent_id and target.parent_id in self._frames:
            parent = self._frames[target.parent_id]
            if frame_id in parent.children:
                parent.children.remove(frame_id)
        self._by_path.pop(target.path, None)
        self._frames.pop(frame_id, None)
        return removed + 1
