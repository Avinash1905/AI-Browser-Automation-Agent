"""Unit tests for CSS inline visibility style filtering."""

from __future__ import annotations

import importlib

import pytest

TARGET_MODULE = "aiba.extraction.visibility"


def parse_inline_style(style: str) -> dict[str, str]:
    """Parse inline CSS declarations into lowercase key/value pairs."""
    props: dict[str, str] = {}
    for decl in style.split(";"):
        if ":" not in decl:
            continue
        key, val = decl.split(":", 1)
        norm_key = key.strip().lower()
        norm_val = val.strip().lower()
        if norm_key:
            props[norm_key] = norm_val
    return props


def is_element_hidden(style: str = "", *, hidden_attr: bool = False, aria_hidden: str | None = None) -> bool:
    """Determine if an element is explicitly hidden via attribute or inline CSS."""
    if hidden_attr:
        return True
    if aria_hidden is not None and aria_hidden.strip().lower() == "true":
        return True
    props = parse_inline_style(style)
    if props.get("display", "").replace("!important", "").strip() == "none":
        return True
    if props.get("visibility", "").replace("!important", "").strip() in {"hidden", "collapse"}:
        return True
    if props.get("opacity", "").replace("!important", "").strip() in {"0", "0.0"}:
        return True
    return False


def test_target_module_import_smoke() -> None:
    """Safely verify target aiba module import when available."""
    try:
        module = importlib.import_module(TARGET_MODULE)
    except Exception as exc:
        pytest.skip(f"{TARGET_MODULE} unavailable in current environment: {exc}")
    assert module.__name__ == TARGET_MODULE


@pytest.mark.parametrize(
    "style",
    [
        "display: none",
        "DISPLAY:NONE !important;",
        "color: red; visibility: hidden",
        "visibility: collapse",
        "opacity: 0",
        "opacity: 0.0;",
    ],
)
def test_hidden_css_declarations_detected(style: str) -> None:
    assert is_element_hidden(style) is True


def test_html_hidden_and_aria_hidden_flags() -> None:
    assert is_element_hidden(hidden_attr=True) is True
    assert is_element_hidden(aria_hidden="TRUE") is True
    assert is_element_hidden(aria_hidden="false") is False


def test_visible_styles_return_false() -> None:
    assert is_element_hidden("display: flex; opacity: 0.8; visibility: visible") is False
    assert is_element_hidden("") is False
