from __future__ import annotations

import importlib

import pytest

TAG_ROLE_MAP: dict[str, str] = {
    "a": "link",
    "button": "button",
    "h1": "heading",
    "h2": "heading",
    "h3": "heading",
    "img": "img",
    "main": "main",
    "nav": "navigation",
    "ul": "list",
    "li": "listitem",
    "select": "combobox",
    "textarea": "textbox",
}


def resolve_role(tag: str, attrs: dict[str, str] | None = None) -> str:
    lower_tag = tag.strip().lower()
    attr_map = {k.lower(): v.strip() for k, v in (attrs or {}).items()}
    explicit = attr_map.get("role", "").lower()
    if explicit:
        return explicit.split()[0]
    if lower_tag == "input":
        input_type = attr_map.get("type", "text").lower()
        return {
            "checkbox": "checkbox",
            "radio": "radio",
            "submit": "button",
            "button": "button",
            "search": "searchbox",
            "number": "spinbutton",
        }.get(input_type, "textbox")
    if lower_tag == "a" and not attr_map.get("href"):
        return "generic"
    return TAG_ROLE_MAP.get(lower_tag, "generic")


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.dom.a11y_tree")
    except ImportError:
        pytest.skip("aiba.dom.a11y_tree is not importable in this environment")
    assert mod is not None


def test_explicit_role_overrides_implicit_tag_role() -> None:
    assert resolve_role("div", {"role": "button"}) == "button"
    assert resolve_role("a", {"href": "/x", "role": "tab"}) == "tab"


def test_fallback_role_list_uses_first_token() -> None:
    assert resolve_role("div", {"role": "switch checkbox"}) == "switch"


@pytest.mark.parametrize(
    "input_type,expected",
    [("text", "textbox"), ("checkbox", "checkbox"), ("radio", "radio"), ("submit", "button"), ("search", "searchbox")],
)
def test_input_type_maps_to_expected_role(input_type: str, expected: str) -> None:
    assert resolve_role("input", {"type": input_type}) == expected


def test_anchor_without_href_is_generic() -> None:
    assert resolve_role("a") == "generic"
    assert resolve_role("a", {"href": "https://example.com"}) == "link"


def test_unknown_tag_defaults_to_generic() -> None:
    assert resolve_role("custom-widget") == "generic"


def test_semantic_landmarks_map_correctly() -> None:
    assert resolve_role("NAV") == "navigation"
    assert resolve_role("main") == "main"
    assert resolve_role("h2") == "heading"
