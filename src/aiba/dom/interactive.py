"""Interactive element detection, viewport filtering, and prominence ranking."""

from __future__ import annotations

from dataclasses import dataclass

from aiba.core.models import Viewport
from aiba.dom.a11y_tree import compute_accessible_name, resolve_role
from aiba.dom.base import INTERACTIVE_TAGS, DomDocument, DomNode

INTERACTIVE_ROLES = frozenset(
    {
        "button",
        "checkbox",
        "combobox",
        "link",
        "listbox",
        "menuitem",
        "option",
        "radio",
        "searchbox",
        "slider",
        "spinbutton",
        "switch",
        "tab",
        "textbox",
    }
)

_ROLE_BASE_SCORE: dict[str, float] = {
    "button": 1.0,
    "textbox": 0.95,
    "searchbox": 0.95,
    "combobox": 0.92,
    "link": 0.85,
    "checkbox": 0.85,
    "radio": 0.85,
    "switch": 0.85,
    "tab": 0.80,
    "menuitem": 0.80,
    "slider": 0.72,
    "spinbutton": 0.72,
}


@dataclass(frozen=True, slots=True)
class RankedElement:
    """Interactive element annotated with actionability index and score."""

    index: int
    node: DomNode
    role: str
    name: str
    score: float
    in_viewport: bool
    overlap_ratio: float


def is_interactive_node(node: DomNode) -> bool:
    """Determine whether a DOM node supports direct user interaction."""
    if not node.is_element:
        return False
    if node.tag in INTERACTIVE_TAGS:
        if node.tag == "a" and "href" not in node.attributes and "onclick" not in node.attributes:
            return False
        if node.tag == "input" and node.attributes.get("type", "").lower() == "hidden":
            return False
        return True
    role = resolve_role(node)
    if role in INTERACTIVE_ROLES:
        return True
    if "onclick" in node.attributes or "contenteditable" in node.attributes:
        return node.attributes.get("contenteditable", "").lower() != "false"
    tabindex = node.attributes.get("tabindex", "").strip()
    if tabindex.lstrip("-").isdigit() and int(tabindex) >= 0:
        return True
    return False


def viewport_overlap_ratio(node: DomNode, viewport: Viewport) -> float:
    """Return fraction of ``node.bounds`` visible inside ``viewport``."""
    if node.bounds is None:
        return 1.0
    area = node.bounds.area
    if area <= 0.0:
        return 0.0
    visible_area = node.bounds.intersection_area(viewport.as_bounding_box())
    return min(1.0, visible_area / area)


def _score_node(
    node: DomNode,
    role: str,
    name: str,
    overlap: float,
) -> float:
    base = _ROLE_BASE_SCORE.get(role, 0.70)
    if name:
        base += 0.25
    if node.id_attr or "data-testid" in node.attributes:
        base += 0.15
    if "name" in node.attributes or "aria-label" in node.attributes:
        base += 0.10
    if node.bounds is not None and node.bounds.area >= 400.0:
        base += 0.10
    if node.is_disabled:
        base -= 0.45
    base += overlap * 0.30
    if node.tag == "button" and node.attributes.get("type", "").lower() == "submit":
        base += 0.12
    return round(base, 4)


class InteractiveElementRanker:
    """Filter and rank actionable DOM elements for agent decision making."""

    def __init__(
        self,
        *,
        min_overlap_ratio: float = 0.1,
        include_disabled: bool = False,
        include_offscreen: bool = False,
    ) -> None:
        if not 0.0 <= min_overlap_ratio <= 1.0:
            raise ValueError("min_overlap_ratio must be between 0.0 and 1.0.")
        self.min_overlap_ratio = min_overlap_ratio
        self.include_disabled = include_disabled
        self.include_offscreen = include_offscreen

    def rank(
        self,
        doc: DomDocument,
        *,
        viewport: Viewport | None = None,
        limit: int | None = None,
    ) -> list[RankedElement]:
        """Return interactive elements sorted descending by prominence score."""
        active_viewport = viewport or Viewport()
        scored: list[tuple[float, DomNode, str, str, bool, float]] = []

        for node in doc.root.iter_elements(include_shadow=True):
            if node.is_hidden:
                continue
            if not self.include_disabled and node.is_disabled:
                continue
            if not is_interactive_node(node):
                continue
            overlap = viewport_overlap_ratio(node, active_viewport)
            in_view = overlap >= self.min_overlap_ratio
            if not in_view and not self.include_offscreen:
                continue
            role = resolve_role(node) or node.tag
            name = compute_accessible_name(node, doc)
            score = _score_node(node, role, name, overlap)
            scored.append((score, node, role, name, in_view, round(overlap, 3)))

        scored.sort(key=lambda entry: (entry[4], entry[0]), reverse=True)
        if limit is not None:
            scored = scored[:limit]

        return [
            RankedElement(
                index=idx,
                node=node,
                role=role,
                name=name,
                score=score,
                in_viewport=in_view,
                overlap_ratio=overlap,
            )
            for idx, (score, node, role, name, in_view, overlap) in enumerate(scored, start=1)
        ]

    def filter_by_role(
        self,
        doc: DomDocument,
        roles: set[str] | frozenset[str],
        *,
        viewport: Viewport | None = None,
    ) -> list[RankedElement]:
        """Return ranked elements matching any role in ``roles``."""
        wanted = {role.lower() for role in roles}
        return [item for item in self.rank(doc, viewport=viewport) if item.role.lower() in wanted]
