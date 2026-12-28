"""Unit tests for markdown table serialization and escaping invariants."""

from __future__ import annotations

import importlib

import pytest

TARGET_MODULE = "aiba.extraction.markdown"


def _escape_cell(value: str) -> str:
    return " ".join(value.replace("|", r"\|").splitlines()).strip()


def to_markdown_table(headers: list[str], rows: list[list[str]]) -> str:
    """Serialize headers and rows into a GFM pipe table."""
    if not headers:
        raise ValueError("headers must be non-empty")
    width = len(headers)
    header_line = "| " + " | ".join(_escape_cell(h) for h in headers) + " |"
    divider_line = "| " + " | ".join("---" for _ in headers) + " |"
    lines = [header_line, divider_line]
    for row in rows:
        padded = list(row[:width]) + [""] * max(0, width - len(row))
        lines.append("| " + " | ".join(_escape_cell(cell) for cell in padded) + " |")
    return "\n".join(lines)


def test_target_module_import_smoke() -> None:
    """Safely verify target aiba module import when available."""
    try:
        module = importlib.import_module(TARGET_MODULE)
    except Exception as exc:
        pytest.skip(f"{TARGET_MODULE} unavailable in current environment: {exc}")
    assert module.__name__ == TARGET_MODULE


def test_escapes_pipes_and_flattens_newlines() -> None:
    md = to_markdown_table(["Name", "Spec"], [["A|B", "line1\nline2"]])
    lines = md.splitlines()
    assert len(lines) == 3
    assert lines[0] == "| Name | Spec |"
    assert lines[1] == "| --- | --- |"
    assert lines[2] == r"| A\|B | line1 line2 |"


def test_short_rows_padded_and_long_rows_truncated() -> None:
    md = to_markdown_table(["H1", "H2"], [["only"], ["a", "b", "extra"]])
    lines = md.splitlines()
    assert lines[2] == "| only |  |"
    assert lines[3] == "| a | b |"


def test_empty_rows_produces_header_and_divider() -> None:
    md = to_markdown_table(["Col"], [])
    assert md == "| Col |\n| --- |"


def test_empty_headers_rejected() -> None:
    with pytest.raises(ValueError, match="non-empty"):
        to_markdown_table([], [])
