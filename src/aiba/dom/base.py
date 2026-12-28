"""Core DOM node schema, traversal helpers, and abstract parser contract."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from aiba.core.models import BoundingBox, ElementInfo

VOID_TAGS = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }
)

INTERACTIVE_TAGS = frozenset(
    {"a", "button", "input", "select", "textarea", "details", "summary", "option"}
)

IGNORED_CONTENT_TAGS = frozenset({"script", "style", "noscript", "template"})


class NodeType(str, Enum):
    """Supported DOM node categories."""

    DOCUMENT = "document"
    ELEMENT = "element"
    TEXT = "text"
    COMMENT = "comment"
    SHADOW_ROOT = "shadow_root"


@dataclass(slots=True)
class DomNode:
    """In-memory DOM tree node with navigation, matching, and serialization helpers."""

    node_id: str
    node_type: NodeType = NodeType.ELEMENT
    tag: str = ""
    attributes: dict[str, str] = field(default_factory=dict)
    text: str = ""
    children: list[DomNode] = field(default_factory=list)
    parent: DomNode | None = field(default=None, repr=False, compare=False)
    bounds: BoundingBox | None = None
    visible: bool = True
    enabled: bool = True
    frame_path: tuple[str, ...] = ()
    shadow_root: DomNode | None = None

    def append_child(self, child: DomNode) -> DomNode:
        """Attach ``child`` to this node and update its parent reference."""
        child.parent = self
        self.children.append(child)
        return child

    @property
    def is_element(self) -> bool:
        return self.node_type is NodeType.ELEMENT

    @property
    def is_text(self) -> bool:
        return self.node_type is NodeType.TEXT

    @property
    def id_attr(self) -> str:
        return self.attributes.get("id", "")

    @property
    def classes(self) -> tuple[str, ...]:
        raw = self.attributes.get("class", "")
        return tuple(part for part in raw.split() if part)

    @property
    def index_in_parent(self) -> int:
        """Return 0-based index among all sibling nodes."""
        if self.parent is None:
            return 0
        for idx, sibling in enumerate(self.parent.children):
            if sibling is self:
                return idx
        return 0

    @property
    def nth_of_type(self) -> int:
        """Return 1-based position among sibling elements sharing the same tag."""
        if self.parent is None:
            return 1
        count = 0
        for sibling in self.parent.children:
            if sibling.is_element and sibling.tag == self.tag:
                count += 1
            if sibling is self:
                return count
        return 1

    @property
    def depth(self) -> int:
        level = 0
        cursor = self.parent
        while cursor is not None:
            level += 1
            cursor = cursor.parent
        return level

    @property
    def is_disabled(self) -> bool:
        return (
            not self.enabled
            or "disabled" in self.attributes
            or self.attributes.get("aria-disabled", "").lower() == "true"
        )

    @property
    def is_hidden(self) -> bool:
        if not self.visible:
            return True
        if "hidden" in self.attributes:
            return True
        if self.attributes.get("aria-hidden", "").lower() == "true":
            return True
        if self.tag == "input" and self.attributes.get("type", "").lower() == "hidden":
            return True
        style = self.attributes.get("style", "").lower().replace(" ", "")
        return "display:none" in style or "visibility:hidden" in style

    def get_attr(self, name: str, default: str = "") -> str:
        return self.attributes.get(name, default)

    def has_class(self, class_name: str) -> bool:
        return class_name in self.classes

    def iter_descendants(self, *, include_shadow: bool = True) -> Iterator[DomNode]:
        """Yield this node and all descendants in depth-first pre-order."""
        yield self
        if include_shadow and self.shadow_root is not None:
            yield from self.shadow_root.iter_descendants(include_shadow=True)
        for child in self.children:
            yield from child.iter_descendants(include_shadow=include_shadow)

    def iter_elements(self, *, include_shadow: bool = True) -> Iterator[DomNode]:
        """Yield all element nodes within this subtree."""
        for node in self.iter_descendants(include_shadow=include_shadow):
            if node.is_element:
                yield node

    def find_all(
        self,
        predicate: Callable[[DomNode], bool],
        *,
        include_shadow: bool = True,
    ) -> list[DomNode]:
        return [
            node
            for node in self.iter_descendants(include_shadow=include_shadow)
            if predicate(node)
        ]

    def find_first(
        self,
        predicate: Callable[[DomNode], bool],
        *,
        include_shadow: bool = True,
    ) -> DomNode | None:
        for node in self.iter_descendants(include_shadow=include_shadow):
            if predicate(node):
                return node
        return None

    def find_by_id(self, element_id: str) -> DomNode | None:
        return self.find_first(lambda node: node.is_element and node.attributes.get("id") == element_id)

    def find_by_tag(self, tag: str) -> list[DomNode]:
        target = tag.lower()
        return self.find_all(lambda node: node.is_element and node.tag == target)

    def text_content(self, *, include_hidden: bool = False) -> str:
        """Collect normalized visible text content from this subtree."""
        if not include_hidden and self.is_hidden:
            return ""
        if self.tag in IGNORED_CONTENT_TAGS:
            return ""
        if self.is_text:
            return self.text
        parts: list[str] = []
        for child in self.children:
            chunk = child.text_content(include_hidden=include_hidden)
            if chunk:
                parts.append(chunk)
        if self.shadow_root is not None:
            shadow_chunk = self.shadow_root.text_content(include_hidden=include_hidden)
            if shadow_chunk:
                parts.append(shadow_chunk)
        return " ".join(" ".join(parts).split())

    def ancestors(self) -> list[DomNode]:
        """Return parent chain ordered from immediate parent up to root."""
        chain: list[DomNode] = []
        cursor = self.parent
        while cursor is not None:
            chain.append(cursor)
            cursor = cursor.parent
        return chain

    def to_element_info(self) -> ElementInfo:
        """Convert this DOM node into a lightweight ``ElementInfo`` model."""
        return ElementInfo(
            element_id=self.node_id,
            tag=self.tag,
            text=self.text_content(),
            role=self.attributes.get("role"),
            name=self.attributes.get("aria-label") or self.attributes.get("name"),
            attributes=dict(self.attributes),
            bounds=self.bounds,
            visible=not self.is_hidden,
            enabled=not self.is_disabled,
            frame_path=self.frame_path,
        )

    def to_dict(self, *, include_children: bool = True) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "node_id": self.node_id,
            "node_type": self.node_type.value,
            "tag": self.tag,
            "attributes": dict(self.attributes),
            "text": self.text,
            "visible": self.visible,
            "enabled": self.enabled,
            "frame_path": list(self.frame_path),
        }
        if include_children:
            payload["children"] = [child.to_dict(include_children=True) for child in self.children]
        return payload


@dataclass(slots=True)
class DomDocument:
    """Top-level parsed DOM document with indexing helpers."""

    root: DomNode
    url: str = ""
    title: str = ""
    node_count: int = 0
    _index: dict[str, DomNode] = field(default_factory=dict, repr=False)

    def rebuild_index(self) -> dict[str, DomNode]:
        """Recompute ``node_id -> DomNode`` lookup table."""
        index: dict[str, DomNode] = {}
        for node in self.root.iter_descendants(include_shadow=True):
            index[node.node_id] = node
        self._index = index
        self.node_count = len(index)
        return index

    def get_node(self, node_id: str) -> DomNode | None:
        if not self._index:
            self.rebuild_index()
        return self._index.get(node_id)


class DomParser(ABC):
    """Abstract interface implemented by concrete DOM parsers."""

    @abstractmethod
    def parse(self, source: str, *, url: str = "") -> DomDocument:
        """Parse markup ``source`` into a ``DomDocument``."""

    def extract_text(self, source: str) -> str:
        """Parse ``source`` and return normalized visible text."""
        return self.parse(source).root.text_content()
