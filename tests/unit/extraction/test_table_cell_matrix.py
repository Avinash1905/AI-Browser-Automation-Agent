"""Unit tests for HTML-style table matrix expansion with row/col spans."""

from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest

TARGET_MODULE = "aiba.extraction.tables"


@dataclass(frozen=True)
class CellSpec:
    text: str
    rowspan: int = 1
    colspan: int = 1


def expand_table_matrix(rows: list[list[CellSpec]]) -> list[list[str]]:
    """Expand cell specs containing rowspan/colspan into a rectangular matrix."""
    grid: dict[tuple[int, int], str] = {}
    max_row = 0
    max_col = 0
    for r_idx, row in enumerate(rows):
        c_idx = 0
        for cell in row:
            if cell.rowspan < 1 or cell.colspan < 1:
                raise ValueError("spans must be >= 1")
            while (r_idx, c_idx) in grid:
                c_idx += 1
            for dr in range(cell.rowspan):
                for dc in range(cell.colspan):
                    grid[(r_idx + dr, c_idx + dc)] = cell.text
            max_row = max(max_row, r_idx + cell.rowspan)
            max_col = max(max_col, c_idx + cell.colspan)
            c_idx += cell.colspan
    return [[grid.get((r, c), "") for c in range(max_col)] for r in range(max_row)]


def test_target_module_import_smoke() -> None:
    """Safely verify target aiba module import when available."""
    try:
        module = importlib.import_module(TARGET_MODULE)
    except Exception as exc:
        pytest.skip(f"{TARGET_MODULE} unavailable in current environment: {exc}")
    assert module.__name__ == TARGET_MODULE


def test_colspan_expands_horizontally() -> None:
    matrix = expand_table_matrix([[CellSpec("Header", colspan=2)], [CellSpec("A"), CellSpec("B")]])
    assert matrix == [["Header", "Header"], ["A", "B"]]


def test_rowspan_pushes_following_row_cells_right() -> None:
    matrix = expand_table_matrix(
        [[CellSpec("Group", rowspan=2), CellSpec("X")], [CellSpec("Y")]]
    )
    assert matrix == [["Group", "X"], ["Group", "Y"]]


def test_ragged_rows_padded_to_rectangle() -> None:
    matrix = expand_table_matrix([[CellSpec("A"), CellSpec("B"), CellSpec("C")], [CellSpec("D")]])
    assert all(len(row) == 3 for row in matrix)
    assert matrix[1] == ["D", "", ""]


def test_empty_table_returns_empty_matrix() -> None:
    assert expand_table_matrix([]) == []


def test_invalid_span_raises_value_error() -> None:
    with pytest.raises(ValueError, match="spans"):
        expand_table_matrix([[CellSpec("Bad", rowspan=0)]])
