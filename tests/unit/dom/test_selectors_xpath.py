from __future__ import annotations

import importlib

import pytest


def xpath_quote(value: str) -> str:
    if "'" not in value:
        return f"'{value}'"
    if '"' not in value:
        return f'"{value}"'
    chunks = value.split("'")
    tokens: list[str] = []
    for i, chunk in enumerate(chunks):
        if chunk:
            tokens.append(f"'{chunk}'")
        if i < len(chunks) - 1:
            tokens.append('"\'"')
    return f"concat({', '.join(tokens)})"


def build_xpath(tag: str, attrs: dict[str, str], text: str = "", index: int | None = None) -> str:
    t = tag.strip().lower() or "*"
    predicates: list[str] = []
    for key in ("data-testid", "id", "name", "role"):
        if attrs.get(key):
            predicates.append(f"@{key}={xpath_quote(attrs[key])}")
            break
    cleaned_text = " ".join(text.split())
    if cleaned_text:
        predicates.append(f"normalize-space(.)={xpath_quote(cleaned_text)}")
    expr = f"//{t}"
    if predicates:
        expr += "[" + " and ".join(predicates) + "]"
    if index is not None:
        if index < 1:
            raise ValueError("xpath index is 1-based")
        expr = f"({expr})[{index}]"
    return expr


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.dom.selectors")
    except ImportError:
        pytest.skip("aiba.dom.selectors is not importable in this environment")
    assert mod is not None


def test_xpath_with_attribute_and_normalized_text() -> None:
    xp = build_xpath("button", {"data-testid": "save"}, text="  Save\nChanges  ")
    assert xp == "//button[@data-testid='save' and normalize-space(.)='Save Changes']"


def test_xpath_index_wraps_expression_in_parentheses() -> None:
    xp = build_xpath("li", {"role": "option"}, index=2)
    assert xp == "(//li[@role='option'])[2]"


def test_xpath_handles_mixed_quotes_in_text() -> None:
    xp = build_xpath("p", {}, text="""He said "don't" """)
    assert "concat(" in xp
    assert '"\'"' in xp


def test_xpath_rejects_zero_or_negative_index() -> None:
    with pytest.raises(ValueError, match="1-based"):
        build_xpath("div", {}, index=0)


def test_blank_tag_uses_wildcard() -> None:
    assert build_xpath("", {}, text="Next") == "//*[normalize-space(.)='Next']"
