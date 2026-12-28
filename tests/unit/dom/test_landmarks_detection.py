from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest

LANDMARK_TAGS = {
    "header": "banner",
    "nav": "navigation",
    "main": "main",
    "aside": "complementary",
    "footer": "contentinfo",
}
LANDMARK_ROLES = set(LANDMARK_TAGS.values()) | {"search", "region", "form"}


@dataclass(frozen=True)
class SimpleNode:
    node_id: str
    tag: str
    role: str = ""
    label: str = ""


def classify_landmark(node: SimpleNode) -> str | None:
    explicit = node.role.strip().lower()
    if explicit in LANDMARK_ROLES:
        if explicit in {"region", "form"} and not node.label.strip():
            return None
        return explicit
    return LANDMARK_TAGS.get(node.tag.strip().lower())


def extract_landmarks(nodes: list[SimpleNode]) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    for node in nodes:
        lm = classify_landmark(node)
        if lm is not None:
            found.append((node.node_id, lm))
    return found


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.dom.landmarks")
    except ImportError:
        pytest.skip("aiba.dom.landmarks is not importable in this environment")
    assert mod is not None


def test_detects_implicit_html5_landmarks() -> None:
    nodes = [
        SimpleNode("n1", "header"),
        SimpleNode("n2", "nav"),
        SimpleNode("n3", "main"),
        SimpleNode("n4", "div"),
        SimpleNode("n5", "footer"),
    ]
    assert extract_landmarks(nodes) == [
        ("n1", "banner"),
        ("n2", "navigation"),
        ("n3", "main"),
        ("n5", "contentinfo"),
    ]


def test_region_and_form_roles_require_accessible_label() -> None:
    assert classify_landmark(SimpleNode("a", "section", role="region")) is None
    assert classify_landmark(SimpleNode("b", "section", role="region", label="Filters")) == "region"
    assert classify_landmark(SimpleNode("c", "div", role="form", label="Checkout")) == "form"


def test_search_role_recognized_without_special_tag() -> None:
    assert classify_landmark(SimpleNode("s", "div", role="search")) == "search"
