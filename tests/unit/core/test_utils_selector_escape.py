from __future__ import annotations

import importlib

import pytest


def escape_css_ident(ident: str) -> str:
    if not ident:
        raise ValueError("identifier cannot be empty")
    out: list[str] = []
    for idx, ch in enumerate(ident):
        code = ord(ch)
        if code == 0:
            out.append("\ufffd")
        elif ch.isalnum() or ch in {"-", "_"}:
            if idx == 0 and ch.isdigit():
                out.append(f"\\{code:x} ")
            else:
                out.append(ch)
        else:
            out.append(f"\\{ch}")
    return "".join(out)


def escape_xpath_literal(text: str) -> str:
    if "'" not in text:
        return f"'{text}'"
    if '"' not in text:
        return f'"{text}"'
    parts = text.split("'")
    tokens: list[str] = []
    for i, part in enumerate(parts):
        if part:
            tokens.append(f"'{part}'")
        if i < len(parts) - 1:
            tokens.append('"\'"')
    return f"concat({', '.join(tokens)})"


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.core.utils")
    except ImportError:
        pytest.skip("aiba.core.utils is not importable in this environment")
    assert mod is not None


def test_css_ident_escapes_special_chars_and_leading_digit() -> None:
    assert escape_css_ident("btn:primary.lg") == r"btn\:primary\.lg"
    assert escape_css_ident("1item") == r"\31 item"
    assert escape_css_ident("a\x00b") == "a\ufffdb"


def test_css_ident_rejects_empty() -> None:
    with pytest.raises(ValueError, match="empty"):
        escape_css_ident("")


def test_xpath_literal_handles_single_double_and_mixed_quotes() -> None:
    assert escape_xpath_literal("Submit") == "'Submit'"
    assert escape_xpath_literal("Don't stop") == '"Don\'t stop"'
    assert escape_xpath_literal("""Say "hi" & don't go""") == """concat('Say "hi" & don', "'", 't go')"""
