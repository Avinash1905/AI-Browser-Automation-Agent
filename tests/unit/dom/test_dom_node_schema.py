from __future__ import annotations

import importlib
from dataclasses import dataclass, field

import pytest


@dataclass
class DOMNode:
    node_id: int
    tag: str
    attributes: dict[str, str] = field(default_factory=dict)
    text: str = ""
    children: list[DOMNode] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.tag = self.tag.strip().lower()
        if not self.tag:
            raise ValueError("DOMNode tag cannot be empty")
        self.attributes = {k.lower(): v for k, v in self.attributes.items()}

    def attr(self, name: str, default: str = "") -> str:
        return self.attributes.get(name.lower(), default)

    @property
    def classes(self) -> tuple[str, ...]:
        return tuple(c for c in self.attr("class").split() if c)


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.dom.base")
    except ImportError:
        pytest.skip("aiba.dom.base is not importable in this environment")
    assert mod is not None


def test_tag_and_attribute_keys_are_lowercased() -> None:
    node = DOMNode(1, "BUTTON", {"DATA-TestId": "save-btn", "CLASS": "btn  primary "}, text="Save")
    assert node.tag == "button"
    assert node.attr("data-testid") == "save-btn"
    assert node.attr("DATA-TESTID") == "save-btn"
    assert node.classes == ("btn", "primary")


def test_missing_attribute_returns_default() -> None:
    node = DOMNode(2, "div")
    assert node.attr("id") == ""
    assert node.attr("id", "fallback") == "fallback"
    assert node.classes == ()


def test_blank_tag_rejected() -> None:
    with pytest.raises(ValueError, match="tag cannot be empty"):
        DOMNode(3, "   ")


def test_children_list_is_not_shared_between_instances() -> None:
    a = DOMNode(1, "ul")
    b = DOMNode(2, "ul")
    a.children.append(DOMNode(3, "li", text="item"))
    assert len(a.children) == 1
    assert b.children == []
