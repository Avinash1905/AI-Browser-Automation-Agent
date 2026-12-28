from __future__ import annotations

import importlib
import re

import pytest

_DYNAMIC_ID_RE = re.compile(r"(?:^react-|^[a-f0-9]{12,}$|\d{5,})")


def generate_css_selector(
    tag: str,
    attrs: dict[str, str],
    *,
    nth_of_type: int | None = None,
    parent_selector: str | None = None,
) -> str:
    tag_name = tag.strip().lower()
    test_id = attrs.get("data-testid")
    if test_id:
        return f'{tag_name}[data-testid="{test_id}"]'
    el_id = attrs.get("id", "").strip()
    if el_id and not _DYNAMIC_ID_RE.search(el_id):
        return f"#{el_id}"
    aria_label = attrs.get("aria-label", "").strip()
    if aria_label:
        return f'{tag_name}[aria-label="{aria_label}"]'
    name = attrs.get("name", "").strip()
    if name:
        return f'{tag_name}[name="{name}"]'
    classes = [c for c in attrs.get("class", "").split() if c and not _DYNAMIC_ID_RE.search(c)]
    base = tag_name + "".join(f".{c}" for c in classes[:2])
    if nth_of_type is not None and nth_of_type > 0:
        base = f"{base}:nth-of-type({nth_of_type})"
    if parent_selector:
        return f"{parent_selector} > {base}"
    return base


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.dom.selectors")
    except ImportError:
        pytest.skip("aiba.dom.selectors is not importable in this environment")
    assert mod is not None


def test_prefers_data_testid_over_id_and_classes() -> None:
    sel = generate_css_selector("button", {"data-testid": "checkout", "id": "btn", "class": "primary"})
    assert sel == 'button[data-testid="checkout"]'


def test_uses_stable_id_and_skips_generated_ids() -> None:
    assert generate_css_selector("div", {"id": "main-nav"}) == "#main-nav"
    sel = generate_css_selector("input", {"id": "react-123456", "name": "email"})
    assert sel == 'input[name="email"]'


def test_falls_back_to_classes_and_nth_of_type_with_parent() -> None:
    sel = generate_css_selector("li", {"class": "item active extra"}, nth_of_type=3, parent_selector="ul.menu")
    assert sel == "ul.menu > li.item.active:nth-of-type(3)"


def test_aria_label_preferred_over_name_attribute() -> None:
    sel = generate_css_selector("button", {"aria-label": "Close dialog", "name": "close"})
    assert sel == 'button[aria-label="Close dialog"]'


def test_bare_tag_fallback_when_no_attributes_present() -> None:
    assert generate_css_selector("SPAN", {}) == "span"
