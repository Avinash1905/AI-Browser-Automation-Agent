"""CSS and XPath selector generation with stability and uniqueness ranking."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from aiba.core.utils import escape_css_identifier, escape_xpath_literal
from aiba.dom.base import DomNode

STABLE_ATTR_PRIORITY: tuple[str, ...] = (
    "data-testid",
    "data-test-id",
    "data-test",
    "data-cy",
    "data-qa",
    "id",
    "name",
    "aria-label",
    "placeholder",
    "role",
    "href",
    "type",
)


class SelectorStrategy(str, Enum):
    """Strategy used to synthesize a selector candidate."""

    TEST_ID = "test_id"
    ID = "id"
    ATTRIBUTE = "attribute"
    CLASS = "class"
    TEXT = "text"
    PATH = "path"


@dataclass(frozen=True, slots=True)
class SelectorCandidate:
    """Generated locator candidate with confidence and uniqueness metadata."""

    selector: str
    kind: str
    strategy: SelectorStrategy
    score: float
    is_unique: bool = False


def _quote_css_attr(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _count_matching_attr(root: DomNode, tag: str | None, attr: str, value: str) -> int:
    count = 0
    for node in root.iter_elements():
        if tag is not None and node.tag != tag:
            continue
        if node.attributes.get(attr) == value:
            count += 1
            if count > 1:
                return count
    return count


def _count_matching_class(root: DomNode, tag: str, classes: tuple[str, ...]) -> int:
    class_set = set(classes)
    count = 0
    for node in root.iter_elements():
        if node.tag == tag and class_set.issubset(node.classes):
            count += 1
            if count > 1:
                return count
    return count


def build_css_path(node: DomNode, *, max_depth: int = 8) -> str:
    """Build a structural CSS selector path using ``nth-of-type`` segments."""
    segments: list[str] = []
    cursor: DomNode | None = node
    steps = 0
    while cursor is not None and cursor.is_element and steps < max_depth:
        if cursor.id_attr:
            segments.append(f"#{escape_css_identifier(cursor.id_attr)}")
            break
        segment = cursor.tag
        parent = cursor.parent
        if parent is not None:
            same_tag = [c for c in parent.children if c.is_element and c.tag == cursor.tag]
            if len(same_tag) > 1:
                segment = f"{cursor.tag}:nth-of-type({cursor.nth_of_type})"
        segments.append(segment)
        cursor = parent
        steps += 1
    segments.reverse()
    return " > ".join(segments) if segments else node.tag


def build_xpath_path(node: DomNode, *, max_depth: int = 10) -> str:
    """Build a structural XPath selector rooted at the nearest element with an ID."""
    segments: list[str] = []
    cursor: DomNode | None = node
    steps = 0
    anchored = False
    while cursor is not None and cursor.is_element and steps < max_depth:
        if cursor.id_attr:
            literal = escape_xpath_literal(cursor.id_attr)
            segments.append(f"//{cursor.tag}[@id={literal}]")
            anchored = True
            break
        index = cursor.nth_of_type
        parent = cursor.parent
        if parent is not None:
            same_tag = sum(1 for c in parent.children if c.is_element and c.tag == cursor.tag)
            segment = f"{cursor.tag}[{index}]" if same_tag > 1 else cursor.tag
        else:
            segment = cursor.tag
        segments.append(segment)
        cursor = parent
        steps += 1
    segments.reverse()
    if anchored:
        return "/".join(segments)
    return "//" + "/".join(segments) if segments else f"//{node.tag}"


class SelectorGenerator:
    """Generate and rank robust CSS and XPath selectors for DOM nodes."""

    def __init__(self, *, max_candidates: int = 8) -> None:
        self.max_candidates = max_candidates

    def generate_css(self, node: DomNode, root: DomNode | None = None) -> list[SelectorCandidate]:
        """Generate ranked CSS selector candidates for ``node``."""
        candidates: list[SelectorCandidate] = []
        seen: set[str] = set()

        def _add(sel: str, strategy: SelectorStrategy, score: float, unique: bool) -> None:
            if sel in seen:
                return
            seen.add(sel)
            candidates.append(
                SelectorCandidate(
                    selector=sel,
                    kind="css",
                    strategy=strategy,
                    score=round(score, 3),
                    is_unique=unique,
                )
            )

        for attr in STABLE_ATTR_PRIORITY:
            val = node.attributes.get(attr, "").strip()
            if not val:
                continue
            if attr == "id":
                sel = f"#{escape_css_identifier(val)}"
                unique = root is None or _count_matching_attr(root, None, "id", val) == 1
                _add(sel, SelectorStrategy.ID, 0.96 if unique else 0.55, unique)
            elif attr.startswith("data-"):
                sel = f"[{attr}={_quote_css_attr(val)}]"
                unique = root is None or _count_matching_attr(root, None, attr, val) == 1
                _add(sel, SelectorStrategy.TEST_ID, 0.99 if unique else 0.60, unique)
            else:
                sel = f"{node.tag}[{attr}={_quote_css_attr(val)}]"
                unique = root is None or _count_matching_attr(root, node.tag, attr, val) == 1
                base = 0.86 if attr in {"name", "aria-label"} else 0.72
                _add(sel, SelectorStrategy.ATTRIBUTE, base if unique else base - 0.30, unique)

        classes = tuple(cls for cls in node.classes if not cls.startswith("js-") and len(cls) <= 40)
        if classes:
            subset = classes[:2]
            sel = node.tag + "".join(f".{escape_css_identifier(cls)}" for cls in subset)
            unique = root is None or _count_matching_class(root, node.tag, subset) == 1
            _add(sel, SelectorStrategy.CLASS, 0.68 if unique else 0.38, unique)

        path_sel = build_css_path(node)
        _add(path_sel, SelectorStrategy.PATH, 0.52, True)

        candidates.sort(key=lambda item: (item.is_unique, item.score), reverse=True)
        return candidates[: self.max_candidates]

    def generate_xpath(self, node: DomNode, root: DomNode | None = None) -> list[SelectorCandidate]:
        """Generate ranked XPath selector candidates for ``node``."""
        candidates: list[SelectorCandidate] = []
        seen: set[str] = set()

        def _add(sel: str, strategy: SelectorStrategy, score: float, unique: bool) -> None:
            if sel in seen:
                return
            seen.add(sel)
            candidates.append(
                SelectorCandidate(
                    selector=sel,
                    kind="xpath",
                    strategy=strategy,
                    score=round(score, 3),
                    is_unique=unique,
                )
            )

        for attr in ("data-testid", "id", "name", "aria-label"):
            val = node.attributes.get(attr, "").strip()
            if not val:
                continue
            literal = escape_xpath_literal(val)
            sel = f"//{node.tag}[@{attr}={literal}]"
            unique = root is None or _count_matching_attr(root, node.tag, attr, val) == 1
            strategy = (
                SelectorStrategy.TEST_ID
                if attr.startswith("data-")
                else SelectorStrategy.ID
                if attr == "id"
                else SelectorStrategy.ATTRIBUTE
            )
            _add(sel, strategy, 0.94 if unique else 0.52, unique)

        text = node.text_content()
        if text and len(text) <= 60:
            literal = escape_xpath_literal(text)
            sel = f"//{node.tag}[normalize-space()={literal}]"
            unique = True
            if root is not None:
                matches = sum(
                    1
                    for candidate in root.iter_elements()
                    if candidate.tag == node.tag and candidate.text_content() == text
                )
                unique = matches == 1
            _add(sel, SelectorStrategy.TEXT, 0.80 if unique else 0.45, unique)

        _add(build_xpath_path(node), SelectorStrategy.PATH, 0.48, True)
        candidates.sort(key=lambda item: (item.is_unique, item.score), reverse=True)
        return candidates[: self.max_candidates]

    def best_selector(self, node: DomNode, root: DomNode | None = None, *, kind: str = "css") -> str:
        """Return the highest-scoring selector expression for ``node``."""
        ranked = self.generate_xpath(node, root) if kind == "xpath" else self.generate_css(node, root)
        return ranked[0].selector if ranked else node.tag
