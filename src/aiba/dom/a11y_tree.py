"""Accessibility tree builder and implicit ARIA role/name resolver."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field

from aiba.core.utils import normalize_whitespace
from aiba.dom.base import DomDocument, DomNode

IMPLICIT_TAG_ROLES: dict[str, str] = {
    "article": "article",
    "aside": "complementary",
    "button": "button",
    "dialog": "dialog",
    "footer": "contentinfo",
    "form": "form",
    "header": "banner",
    "img": "img",
    "li": "listitem",
    "main": "main",
    "nav": "navigation",
    "ol": "list",
    "option": "option",
    "progress": "progressbar",
    "section": "region",
    "select": "combobox",
    "summary": "button",
    "table": "table",
    "tbody": "rowgroup",
    "td": "cell",
    "textarea": "textbox",
    "th": "columnheader",
    "thead": "rowgroup",
    "tr": "row",
    "ul": "list",
}

INPUT_TYPE_ROLES: dict[str, str] = {
    "button": "button",
    "checkbox": "checkbox",
    "email": "textbox",
    "image": "button",
    "number": "spinbutton",
    "radio": "radio",
    "range": "slider",
    "reset": "button",
    "search": "searchbox",
    "submit": "button",
    "tel": "textbox",
    "text": "textbox",
    "url": "textbox",
}

HEADING_TAGS = frozenset({"h1", "h2", "h3", "h4", "h5", "h6"})
SEMANTIC_ROLES = frozenset(
    {
        "alert",
        "article",
        "banner",
        "button",
        "checkbox",
        "combobox",
        "complementary",
        "contentinfo",
        "dialog",
        "form",
        "heading",
        "img",
        "link",
        "list",
        "listbox",
        "listitem",
        "main",
        "menu",
        "menuitem",
        "navigation",
        "option",
        "progressbar",
        "radio",
        "region",
        "row",
        "search",
        "searchbox",
        "slider",
        "spinbutton",
        "switch",
        "tab",
        "table",
        "tablist",
        "tabpanel",
        "textbox",
    }
)


def resolve_role(node: DomNode) -> str | None:
    """Resolve explicit ARIA role or implicit semantic role for ``node``."""
    if not node.is_element:
        return None
    explicit = node.attributes.get("role", "").strip().lower()
    if explicit:
        first_role = explicit.split()[0]
        if first_role in {"none", "presentation"}:
            return None
        return first_role
    tag = node.tag
    if tag in HEADING_TAGS:
        return "heading"
    if tag == "a" and "href" in node.attributes:
        return "link"
    if tag == "input":
        input_type = node.attributes.get("type", "text").strip().lower()
        return INPUT_TYPE_ROLES.get(input_type, "textbox")
    return IMPLICIT_TAG_ROLES.get(tag)


def compute_accessible_name(node: DomNode, doc: DomDocument | None = None) -> str:
    """Compute an element's accessible name using standard precedence heuristics."""
    aria_label = node.attributes.get("aria-label", "").strip()
    if aria_label:
        return normalize_whitespace(aria_label)

    labelled_by = node.attributes.get("aria-labelledby", "").strip()
    if labelled_by and doc is not None:
        parts: list[str] = []
        for ref_id in labelled_by.split():
            target = doc.root.find_by_id(ref_id)
            if target is not None:
                text = target.text_content()
                if text:
                    parts.append(text)
        if parts:
            return normalize_whitespace(" ".join(parts))

    if node.tag == "img":
        alt = node.attributes.get("alt", "").strip()
        if alt:
            return normalize_whitespace(alt)

    if node.tag in {"input", "textarea", "select"}:
        element_id = node.attributes.get("id", "").strip()
        if element_id and doc is not None:
            label = doc.root.find_first(
                lambda n: n.is_element and n.tag == "label" and n.attributes.get("for") == element_id
            )
            if label is not None:
                text = label.text_content()
                if text:
                    return normalize_whitespace(text)
        placeholder = node.attributes.get("placeholder", "").strip()
        if placeholder:
            return normalize_whitespace(placeholder)
        title = node.attributes.get("title", "").strip()
        if title:
            return normalize_whitespace(title)
        if node.tag == "input" and node.attributes.get("type", "").lower() in {"submit", "button", "reset"}:
            value = node.attributes.get("value", "").strip()
            if value:
                return normalize_whitespace(value)

    title_attr = node.attributes.get("title", "").strip()
    text = node.text_content()
    if text:
        return normalize_whitespace(text)
    if title_attr:
        return normalize_whitespace(title_attr)
    return ""


def compute_states(node: DomNode) -> dict[str, bool | int | str]:
    """Extract relevant ARIA and HTML state flags for ``node``."""
    states: dict[str, bool | int | str] = {}
    if node.is_disabled:
        states["disabled"] = True
    if "checked" in node.attributes or node.attributes.get("aria-checked") == "true":
        states["checked"] = True
    if "required" in node.attributes or node.attributes.get("aria-required") == "true":
        states["required"] = True
    if "readonly" in node.attributes or node.attributes.get("aria-readonly") == "true":
        states["readonly"] = True
    expanded = node.attributes.get("aria-expanded")
    if expanded in {"true", "false"}:
        states["expanded"] = expanded == "true"
    selected = node.attributes.get("aria-selected")
    if selected in {"true", "false"}:
        states["selected"] = selected == "true"
    if node.tag in HEADING_TAGS:
        states["level"] = int(node.tag[1])
    elif "aria-level" in node.attributes and node.attributes["aria-level"].isdigit():
        states["level"] = int(node.attributes["aria-level"])
    return states


@dataclass(slots=True)
class A11yNode:
    """Node inside a simplified accessibility tree."""

    node_id: str
    role: str
    name: str = ""
    value: str = ""
    states: dict[str, bool | int | str] = field(default_factory=dict)
    children: list[A11yNode] = field(default_factory=list)

    def iter_nodes(self) -> Iterator[A11yNode]:
        yield self
        for child in self.children:
            yield from child.iter_nodes()

    def find_by_role(self, role: str, *, name_contains: str | None = None) -> list[A11yNode]:
        target_role = role.lower()
        needle = name_contains.lower() if name_contains is not None else None
        matches: list[A11yNode] = []
        for item in self.iter_nodes():
            if item.role != target_role:
                continue
            if needle is not None and needle not in item.name.lower():
                continue
            matches.append(item)
        return matches

    def format_tree(self, indent: int = 0) -> str:
        prefix = "  " * indent
        label = f' "{self.name}"' if self.name else ""
        state_str = ""
        if self.states:
            formatted = ", ".join(
                f"{k}={v}" if not isinstance(v, bool) else k
                for k, v in sorted(self.states.items())
                if v is not False
            )
            if formatted:
                state_str = f" [{formatted}]"
        lines = [f"{prefix}- {self.role}{label}{state_str} (#{self.node_id})"]
        for child in self.children:
            lines.append(child.format_tree(indent + 1))
        return "\n".join(lines)


class AccessibilityTreeBuilder:
    """Build a compact accessibility tree from a parsed ``DomDocument``."""

    def __init__(self, *, include_hidden: bool = False) -> None:
        self.include_hidden = include_hidden

    def build(self, doc: DomDocument) -> A11yNode:
        """Transform ``doc`` into an ``A11yNode`` hierarchy rooted at ``document``."""
        root = A11yNode(node_id=doc.root.node_id, role="document", name=doc.title)
        for child in doc.root.children:
            self._visit(child, root, doc)
        return root

    def _visit(self, node: DomNode, parent_a11y: A11yNode, doc: DomDocument) -> None:
        if not self.include_hidden and node.is_hidden:
            return
        if not node.is_element:
            return
        role = resolve_role(node)
        target_parent = parent_a11y
        if role is not None and role in SEMANTIC_ROLES:
            a11y_node = A11yNode(
                node_id=node.node_id,
                role=role,
                name=compute_accessible_name(node, doc),
                value=node.attributes.get("value", ""),
                states=compute_states(node),
            )
            parent_a11y.children.append(a11y_node)
            target_parent = a11y_node
        for child in node.children:
            self._visit(child, target_parent, doc)
        if node.shadow_root is not None:
            self._visit(node.shadow_root, target_parent, doc)
