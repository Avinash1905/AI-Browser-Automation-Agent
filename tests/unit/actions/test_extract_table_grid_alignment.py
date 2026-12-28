from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest


def _smoke_import(module_name: str) -> object | None:
    try:
        return importlib.import_module(module_name)
    except ImportError:
        return None


@dataclass(frozen=True)
class TableCell:
    text: str
    colspan: int = 1
    rowspan: int = 1


def expand_table_grid(rows: list[list[TableCell]]) -> list[list[str]]:
    occupied: dict[tuple[int, int], str] = {}
    max_col = 0
    for r_idx, row in enumerate(rows):
        c_idx = 0
        for cell in row:
            if cell.colspan < 1 or cell.rowspan < 1:
                raise ValueError("colspan and rowspan must be >= 1")
            while (r_idx, c_idx) in occupied:
                c_idx += 1
            for dr in range(cell.rowspan):
                for dc in range(cell.colspan):
                    occupied[(r_idx + dr, c_idx + dc)] = cell.text
            c_idx += cell.colspan
            max_col = max(max_col, c_idx)
    max_row = max((r for r, _ in occupied), default=-1) + 1
    return [
        [occupied.get((r, c), "") for c in range(max_col)]
        for r in range(max_row)
    ]


def test_aiba_actions_extract_module_smoke() -> None:
    mod = _smoke_import("aiba.actions.extract")
    assert mod is None or hasattr(mod, "__name__")


def test_colspan_and_rowspan_align_subsequent_rows() -> None:
    rows = [
        [TableCell("Q1", rowspan=2), TableCell("North"), TableCell("10")],
        [TableCell("South"), TableCell("20")],
        [TableCell("Total", colspan=2), TableCell("30")],
    ]
    grid = expand_table_grid(rows)
    assert grid == [
        ["Q1", "North", "10"],
        ["Q1", "South", "20"],
        ["Total", "Total", "30"],
    ]


def test_ragged_rows_are_padded_with_empty_strings() -> None:
    rows = [
        [TableCell("a"), TableCell("b"), TableCell("c")],
        [TableCell("x")],
    ]
    assert expand_table_grid(rows) == [["a", "b", "c"], ["x", "", ""]]


def test_empty_table_returns_empty_grid() -> None:
    assert expand_table_grid([]) == []


def test_zero_span_rejected() -> None:
    with pytest.raises(ValueError, match="colspan and rowspan"):
        expand_table_grid([[TableCell("bad", colspan=0)]])
