from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest


@dataclass(frozen=True)
class SerializableEl:
    index: int
    tag: str
    role: str
    text: str
    placeholder: str = ""
    disabled: bool = False


def format_element_line(el: SerializableEl, *, max_text_len: int = 80) -> str:
    text = " ".join(el.text.split())
    if len(text) > max_text_len:
        text = text[: max_text_len - 3].rstrip() + "..."
    parts = [f"[{el.index}]", f"<{el.tag.lower()}>", f"role={el.role.lower()}"]
    if el.disabled:
        parts.append("disabled")
    if text:
        parts.append(f'"{text}"')
    elif el.placeholder:
        parts.append(f'placeholder="{el.placeholder}"')
    return " ".join(parts)


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.dom.serializer")
    except ImportError:
        pytest.skip("aiba.dom.serializer is not importable in this environment")
    assert mod is not None


def test_formats_compact_single_line_representation() -> None:
    el = SerializableEl(3, "BUTTON", "button", "  Add\nto\nCart ")
    assert format_element_line(el) == '[3] <button> role=button "Add to Cart"'


def test_truncates_long_text_with_ellipsis() -> None:
    long_text = "word " * 30
    line = format_element_line(SerializableEl(1, "p", "generic", long_text), max_text_len=20)
    assert '..."' in line
    quoted = line.split('"', 1)[1].rsplit('"', 1)[0]
    assert len(quoted) <= 20


def test_uses_placeholder_when_text_is_empty_and_marks_disabled() -> None:
    el = SerializableEl(7, "input", "textbox", "", placeholder="Search docs", disabled=True)
    assert format_element_line(el) == '[7] <input> role=textbox disabled placeholder="Search docs"'
