"""Semantic landmark region extraction and structured form field grouping."""

from __future__ import annotations

from dataclasses import dataclass, field

from aiba.core.utils import normalize_whitespace
from aiba.dom.a11y_tree import compute_accessible_name, resolve_role
from aiba.dom.base import DomDocument, DomNode
from aiba.dom.selectors import SelectorGenerator

LANDMARK_ROLES = frozenset(
    {
        "banner",
        "complementary",
        "contentinfo",
        "form",
        "main",
        "navigation",
        "region",
        "search",
    }
)


@dataclass(frozen=True, slots=True)
class LandmarkGroup:
    """Semantic region grouping related page content and links."""

    node_id: str
    role: str
    label: str
    tag: str
    link_count: int
    control_count: int
    text_preview: str


@dataclass(frozen=True, slots=True)
class FormFieldInfo:
    """Structured metadata for a single control inside an HTML form."""

    node_id: str
    tag: str
    field_type: str
    name: str
    label: str
    placeholder: str
    value: str
    required: bool
    disabled: bool
    selector: str
    options: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class FormGroup:
    """Structured representation of a ``<form>`` and its constituent fields."""

    node_id: str
    action: str
    method: str
    label: str
    fields: tuple[FormFieldInfo, ...] = ()
    submit_buttons: tuple[str, ...] = field(default_factory=tuple)

    def required_fields(self) -> list[FormFieldInfo]:
        return [item for item in self.fields if item.required]

    def find_field(self, query: str) -> FormFieldInfo | None:
        needle = query.strip().lower()
        for item in self.fields:
            if item.name.lower() == needle or needle in item.label.lower():
                return item
        return None


def _is_landmark(node: DomNode) -> tuple[bool, str]:
    role = resolve_role(node)
    if role not in LANDMARK_ROLES:
        return False, ""
    if role == "region" and not (
        node.attributes.get("aria-label") or node.attributes.get("aria-labelledby")
    ):
        return False, ""
    return True, role


def extract_landmarks(doc: DomDocument, *, preview_length: int = 120) -> list[LandmarkGroup]:
    """Identify semantic page landmarks with control counts and text previews."""
    groups: list[LandmarkGroup] = []
    for node in doc.root.iter_elements(include_shadow=True):
        if node.is_hidden:
            continue
        matched, role = _is_landmark(node)
        if not matched:
            continue
        label = compute_accessible_name(node, doc) if role != "main" else (
            node.attributes.get("aria-label", "")
        )
        links = sum(1 for desc in node.iter_elements() if desc.tag == "a" and "href" in desc.attributes)
        controls = sum(
            1
            for desc in node.iter_elements()
            if desc.tag in {"button", "input", "select", "textarea"}
        )
        preview = normalize_whitespace(node.text_content())[:preview_length]
        groups.append(
            LandmarkGroup(
                node_id=node.node_id,
                role=role,
                label=label,
                tag=node.tag,
                link_count=links,
                control_count=controls,
                text_preview=preview,
            )
        )
    return groups


def _extract_select_options(node: DomNode) -> tuple[str, ...]:
    options: list[str] = []
    for child in node.iter_elements(include_shadow=False):
        if child.tag == "option":
            label = child.text_content() or child.attributes.get("value", "")
            if label:
                options.append(label)
    return tuple(options)


def _extract_field(
    node: DomNode,
    doc: DomDocument,
    selector_gen: SelectorGenerator,
) -> FormFieldInfo:
    field_type = node.attributes.get("type", "text").lower() if node.tag == "input" else node.tag
    options = _extract_select_options(node) if node.tag == "select" else ()
    return FormFieldInfo(
        node_id=node.node_id,
        tag=node.tag,
        field_type=field_type,
        name=node.attributes.get("name", ""),
        label=compute_accessible_name(node, doc),
        placeholder=node.attributes.get("placeholder", ""),
        value=node.attributes.get("value", ""),
        required="required" in node.attributes or node.attributes.get("aria-required") == "true",
        disabled=node.is_disabled,
        selector=selector_gen.best_selector(node, doc.root),
        options=options,
    )


def extract_forms(
    doc: DomDocument,
    *,
    selector_generator: SelectorGenerator | None = None,
) -> list[FormGroup]:
    """Group all ``<form>`` elements with their fields and submit controls."""
    selector_gen = selector_generator or SelectorGenerator()
    forms: list[FormGroup] = []

    for form_node in doc.root.find_by_tag("form"):
        if form_node.is_hidden:
            continue
        fields: list[FormFieldInfo] = []
        submits: list[str] = []

        for desc in form_node.iter_elements(include_shadow=True):
            if desc is form_node or desc.is_hidden:
                continue
            if desc.tag in {"input", "textarea", "select"}:
                input_type = desc.attributes.get("type", "").lower()
                if desc.tag == "input" and input_type == "hidden":
                    continue
                if desc.tag == "input" and input_type == "submit":
                    label = desc.attributes.get("value", "").strip() or "Submit"
                    submits.append(label)
                    continue
                fields.append(_extract_field(desc, doc, selector_gen))
            elif desc.tag == "button":
                btn_type = desc.attributes.get("type", "submit").lower()
                if btn_type == "submit":
                    submits.append(desc.text_content() or "Submit")

        forms.append(
            FormGroup(
                node_id=form_node.node_id,
                action=form_node.attributes.get("action", ""),
                method=form_node.attributes.get("method", "GET").upper(),
                label=compute_accessible_name(form_node, doc) if (
                    form_node.attributes.get("aria-label")
                    or form_node.attributes.get("aria-labelledby")
                ) else "",
                fields=tuple(fields),
                submit_buttons=tuple(submits),
            )
        )
    return forms
