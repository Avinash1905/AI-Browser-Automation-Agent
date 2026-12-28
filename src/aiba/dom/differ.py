"""DOM snapshot diffing and incremental mutation tracking."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from aiba.core.cache import hash_object
from aiba.dom.base import DomDocument, DomNode
from aiba.dom.selectors import build_css_path


class MutationKind(str, Enum):
    """Types of structural or content changes between DOM snapshots."""

    ADDED = "added"
    REMOVED = "removed"
    TEXT_CHANGED = "text_changed"
    ATTR_CHANGED = "attr_changed"


@dataclass(frozen=True, slots=True)
class SnapshotNode:
    """Compact immutable representation of a DOM element for diffing."""

    key: str
    tag: str
    text: str
    attributes: tuple[tuple[str, str], ...]
    node_id: str

    def attr_dict(self) -> dict[str, str]:
        return dict(self.attributes)


@dataclass(frozen=True, slots=True)
class DomMutation:
    """Single detected change between two DOM snapshots."""

    kind: MutationKind
    key: str
    tag: str
    detail: str
    old_value: str = ""
    new_value: str = ""


@dataclass(frozen=True, slots=True)
class DomDiff:
    """Structured delta comparing ``before`` and ``after`` DOM snapshots."""

    before_hash: str
    after_hash: str
    mutations: tuple[DomMutation, ...] = ()

    @property
    def has_changes(self) -> bool:
        return bool(self.mutations)

    def by_kind(self, kind: MutationKind) -> list[DomMutation]:
        return [mutation for mutation in self.mutations if mutation.kind is kind]

    def summary(self) -> dict[str, int]:
        counts = {kind.value: 0 for kind in MutationKind}
        for mutation in self.mutations:
            counts[mutation.kind.value] += 1
        return counts


@dataclass(slots=True)
class DomSnapshot:
    """Canonical keyed snapshot of a ``DomDocument``."""

    snapshot_id: str
    url: str
    digest: str
    nodes: dict[str, SnapshotNode] = field(default_factory=dict)

    @classmethod
    def from_document(cls, doc: DomDocument, *, snapshot_id: str = "") -> DomSnapshot:
        """Capture a diffable snapshot from ``doc``."""
        nodes: dict[str, SnapshotNode] = {}
        seen_keys: dict[str, int] = {}
        for node in doc.root.iter_elements(include_shadow=True):
            base_key = _node_key(node)
            count = seen_keys.get(base_key, 0) + 1
            seen_keys[base_key] = count
            key = base_key if count == 1 else f"{base_key}[{count}]"
            direct_text = _direct_text(node)
            attrs = tuple(sorted((k, v) for k, v in node.attributes.items()))
            nodes[key] = SnapshotNode(
                key=key,
                tag=node.tag,
                text=direct_text,
                attributes=attrs,
                node_id=node.node_id,
            )
        digest = hash_object(
            {
                key: (item.tag, item.text, item.attributes)
                for key, item in sorted(nodes.items())
            },
            length=16,
        )
        return cls(
            snapshot_id=snapshot_id or digest,
            url=doc.url,
            digest=digest,
            nodes=nodes,
        )


def _node_key(node: DomNode) -> str:
    test_id = node.attributes.get("data-testid")
    if test_id:
        return f"testid:{test_id}"
    if node.id_attr:
        return f"id:{node.id_attr}"
    return f"path:{build_css_path(node, max_depth=10)}"


def _direct_text(node: DomNode) -> str:
    parts = [child.text for child in node.children if child.is_text and child.text]
    return " ".join(parts).strip()


def diff_snapshots(before: DomSnapshot, after: DomSnapshot) -> DomDiff:
    """Compute structural, text, and attribute mutations between two snapshots."""
    if before.digest == after.digest:
        return DomDiff(before_hash=before.digest, after_hash=after.digest, mutations=())

    mutations: list[DomMutation] = []
    before_keys = set(before.nodes.keys())
    after_keys = set(after.nodes.keys())

    for key in sorted(after_keys - before_keys):
        added = after.nodes[key]
        mutations.append(
            DomMutation(
                kind=MutationKind.ADDED,
                key=key,
                tag=added.tag,
                detail=f"Added <{added.tag}>",
                new_value=added.text,
            )
        )

    for key in sorted(before_keys - after_keys):
        removed = before.nodes[key]
        mutations.append(
            DomMutation(
                kind=MutationKind.REMOVED,
                key=key,
                tag=removed.tag,
                detail=f"Removed <{removed.tag}>",
                old_value=removed.text,
            )
        )

    for key in sorted(before_keys & after_keys):
        left = before.nodes[key]
        right = after.nodes[key]
        if left.text != right.text:
            mutations.append(
                DomMutation(
                    kind=MutationKind.TEXT_CHANGED,
                    key=key,
                    tag=right.tag,
                    detail=f"Text changed on <{right.tag}>",
                    old_value=left.text,
                    new_value=right.text,
                )
            )
        left_attrs = left.attr_dict()
        right_attrs = right.attr_dict()
        for attr in sorted(set(left_attrs.keys()) | set(right_attrs.keys())):
            old_val = left_attrs.get(attr, "")
            new_val = right_attrs.get(attr, "")
            if old_val != new_val:
                mutations.append(
                    DomMutation(
                        kind=MutationKind.ATTR_CHANGED,
                        key=key,
                        tag=right.tag,
                        detail=f"Attribute '{attr}' changed on <{right.tag}>",
                        old_value=old_val,
                        new_value=new_val,
                    )
                )

    return DomDiff(
        before_hash=before.digest,
        after_hash=after.digest,
        mutations=tuple(mutations),
    )


class MutationTracker:
    """Maintain rolling snapshot history and emit diffs for each update."""

    def __init__(self, *, max_history: int = 20) -> None:
        if max_history < 2:
            raise ValueError("max_history must be at least 2.")
        self.max_history = max_history
        self._snapshots: list[DomSnapshot] = []
        self._diffs: list[DomDiff] = []

    def record(self, doc: DomDocument, *, snapshot_id: str = "") -> DomDiff | None:
        """Capture ``doc`` and return diff against the previous snapshot if present."""
        snapshot = DomSnapshot.from_document(doc, snapshot_id=snapshot_id)
        diff: DomDiff | None = None
        if self._snapshots:
            diff = diff_snapshots(self._snapshots[-1], snapshot)
            self._diffs.append(diff)
            if len(self._diffs) > self.max_history - 1:
                self._diffs.pop(0)
        self._snapshots.append(snapshot)
        if len(self._snapshots) > self.max_history:
            self._snapshots.pop(0)
        return diff

    @property
    def latest_snapshot(self) -> DomSnapshot | None:
        return self._snapshots[-1] if self._snapshots else None

    @property
    def diffs(self) -> tuple[DomDiff, ...]:
        return tuple(self._diffs)

    def clear(self) -> None:
        self._snapshots.clear()
        self._diffs.clear()
