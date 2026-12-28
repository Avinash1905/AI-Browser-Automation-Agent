"""Spatial clustering, reading-order sorting, and heuristic layout labeling."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Sequence

from .base import BoundingBox, VisualElement, compute_box_union


class LayoutRole(str, Enum):
    """Coarse semantic region labels inferred from page geometry."""

    HEADER = "header"
    FOOTER = "footer"
    SIDEBAR = "sidebar"
    TOOLBAR = "toolbar"
    MODAL = "modal"
    CARD = "card"
    ROW = "row"
    CONTENT = "content"


@dataclass(frozen=True, slots=True)
class LayoutCluster:
    """Group of spatially coherent UI elements with an inferred layout role."""

    cluster_id: int
    role: LayoutRole
    bounds: BoundingBox
    elements: tuple[VisualElement, ...] = field(default_factory=tuple)

    @property
    def density(self) -> float:
        """Ratio of combined child box area to enclosing cluster area."""
        if self.bounds.area == 0:
            return 0.0
        child_area = sum(el.box.area for el in self.elements)
        return min(1.0, child_area / self.bounds.area)


class _DisjointSet:
    """Minimal union-find structure for box clustering."""

    def __init__(self, size: int) -> None:
        self.parent = list(range(size))
        self.rank = [0] * size

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return
        if self.rank[ra] < self.rank[rb]:
            ra, rb = rb, ra
        self.parent[rb] = ra
        if self.rank[ra] == self.rank[rb]:
            self.rank[ra] += 1


def box_edge_distance(a: BoundingBox, b: BoundingBox) -> tuple[int, int]:
    """Return ``(dx, dy)`` edge gap between two boxes (0 when overlapping)."""
    dx = max(0, max(a.x - b.x2, b.x - a.x2))
    dy = max(0, max(a.y - b.y2, b.y - a.y2))
    return dx, dy


def sort_reading_order(
    elements: Sequence[VisualElement],
    row_tolerance: int = 12,
) -> list[VisualElement]:
    """Sort elements top-to-bottom in visual rows, then left-to-right."""
    if not elements:
        return []
    ordered_y = sorted(elements, key=lambda el: (el.box.y, el.box.x))
    rows: list[list[VisualElement]] = []
    row_anchors: list[float] = []

    for el in ordered_y:
        cy = el.box.center[1]
        if rows and abs(cy - row_anchors[-1]) <= row_tolerance:
            rows[-1].append(el)
            row_anchors[-1] = sum(item.box.center[1] for item in rows[-1]) / len(rows[-1])
        else:
            rows.append([el])
            row_anchors.append(cy)

    result: list[VisualElement] = []
    for row in rows:
        result.extend(sorted(row, key=lambda el: (el.box.x, el.box.y)))
    return result


def infer_layout_role(
    bounds: BoundingBox,
    elements: Sequence[VisualElement],
    viewport_width: int,
    viewport_height: int,
) -> LayoutRole:
    """Classify a cluster rectangle into a semantic :class:`LayoutRole`."""
    if viewport_width <= 0 or viewport_height <= 0:
        raise ValueError("Viewport dimensions must be positive")
    w_ratio = bounds.width / viewport_width
    h_ratio = bounds.height / viewport_height
    cx, cy = bounds.center
    nx = cx / viewport_width
    ny = cy / viewport_height

    if bounds.y <= int(0.08 * viewport_height) and w_ratio >= 0.55 and h_ratio <= 0.16:
        if len(elements) >= 3 and h_ratio <= 0.08:
            return LayoutRole.TOOLBAR
        return LayoutRole.HEADER
    if bounds.y2 >= int(0.90 * viewport_height) and w_ratio >= 0.55 and h_ratio <= 0.18:
        return LayoutRole.FOOTER
    if w_ratio <= 0.30 and h_ratio >= 0.45 and (nx < 0.25 or nx > 0.75):
        return LayoutRole.SIDEBAR
    if 0.30 <= w_ratio <= 0.75 and 0.25 <= h_ratio <= 0.75:
        if abs(nx - 0.5) <= 0.12 and abs(ny - 0.5) <= 0.15:
            return LayoutRole.MODAL
    if len(elements) >= 2:
        centers_y = [el.box.center[1] for el in elements]
        if (max(centers_y) - min(centers_y)) <= 16:
            return LayoutRole.ROW
    if w_ratio <= 0.45 and h_ratio <= 0.45:
        return LayoutRole.CARD
    return LayoutRole.CONTENT


def cluster_elements(
    elements: Sequence[VisualElement],
    viewport_width: int,
    viewport_height: int,
    max_gap_x: int = 24,
    max_gap_y: int = 20,
) -> list[LayoutCluster]:
    """Merge nearby elements using union-find and label each resulting cluster."""
    if max_gap_x < 0 or max_gap_y < 0:
        raise ValueError("Gap thresholds must be non-negative")
    if not elements:
        return []

    n = len(elements)
    ds = _DisjointSet(n)
    for i in range(n):
        box_a = elements[i].box
        for j in range(i + 1, n):
            dx, dy = box_edge_distance(box_a, elements[j].box)
            if dx <= max_gap_x and dy <= max_gap_y:
                ds.union(i, j)

    groups: dict[int, list[VisualElement]] = {}
    for idx, el in enumerate(elements):
        root = ds.find(idx)
        groups.setdefault(root, []).append(el)

    clusters: list[LayoutCluster] = []
    ordered_groups = sorted(
        groups.values(),
        key=lambda grp: (
            min(e.box.y for e in grp),
            min(e.box.x for e in grp),
        ),
    )
    for cid, grp in enumerate(ordered_groups):
        sorted_grp = tuple(sort_reading_order(grp))
        union_box = compute_box_union(e.box for e in sorted_grp)
        assert union_box is not None
        role = infer_layout_role(union_box, sorted_grp, viewport_width, viewport_height)
        clusters.append(
            LayoutCluster(
                cluster_id=cid,
                role=role,
                bounds=union_box,
                elements=sorted_grp,
            )
        )
    return clusters


def group_into_columns(
    clusters: Sequence[LayoutCluster],
    overlap_threshold: float = 0.25,
) -> list[list[LayoutCluster]]:
    """Bucket layout clusters into vertical columns based on horizontal overlap."""
    if not clusters:
        return []
    ordered = sorted(clusters, key=lambda c: c.bounds.x)
    columns: list[list[LayoutCluster]] = []
    col_ranges: list[tuple[int, int]] = []

    for cluster in ordered:
        b = cluster.bounds
        placed = False
        for idx, (cx1, cx2) in enumerate(col_ranges):
            inter = max(0, min(b.x2, cx2) - max(b.x, cx1))
            min_w = max(1, min(b.width, cx2 - cx1))
            if inter / min_w >= overlap_threshold:
                columns[idx].append(cluster)
                col_ranges[idx] = (min(cx1, b.x), max(cx2, b.x2))
                placed = True
                break
        if not placed:
            columns.append([cluster])
            col_ranges.append((b.x, b.x2))

    for col in columns:
        col.sort(key=lambda c: c.bounds.y)
    return columns


def build_layout_summary(clusters: Sequence[LayoutCluster]) -> dict[str, int]:
    """Count clusters grouped by inferred :class:`LayoutRole` value."""
    summary: dict[str, int] = {}
    for cluster in clusters:
        key = cluster.role.value
        summary[key] = summary.get(key, 0) + 1
    return summary
