"""HTML table extractor and normalizer using the Python standard library."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Any

from aiba.extraction.base import BaseExtractor, DocumentInput, ExtractedRecord

_SPACE_RE = re.compile(r"\s+")
_NON_IDENT_RE = re.compile(r"[^a-z0-9]+")


def clean_cell_text(text: str) -> str:
    """Collapse internal whitespace and trim surrounding spaces."""
    return _SPACE_RE.sub(" ", text).strip()


def normalize_headers(raw_headers: list[str], *, snake_case: bool = True) -> list[str]:
    """Normalize and deduplicate table header names."""
    seen: dict[str, int] = {}
    result: list[str] = []
    for idx, header in enumerate(raw_headers):
        cleaned = clean_cell_text(header)
        if not cleaned:
            base = f"col_{idx + 1}"
        elif snake_case:
            base = _NON_IDENT_RE.sub("_", cleaned.lower()).strip("_") or f"col_{idx + 1}"
        else:
            base = cleaned
        count = seen.get(base, 0) + 1
        seen[base] = count
        result.append(base if count == 1 else f"{base}_{count}")
    return result


@dataclass(slots=True)
class ExtractedTable:
    """Normalized rectangular representation of a single HTML ``<table>``."""

    index: int
    headers: list[str]
    rows: list[list[str]]
    caption: str = ""
    table_id: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def column_count(self) -> int:
        """Number of normalized columns."""
        return len(self.headers)

    @property
    def row_count(self) -> int:
        """Number of data rows."""
        return len(self.rows)

    def to_records(self) -> list[dict[str, str]]:
        """Convert rows into header-keyed dictionaries."""
        return [
            {self.headers[i]: row[i] for i in range(len(self.headers))}
            for row in self.rows
        ]


@dataclass(slots=True)
class _TableBuildState:
    index: int
    table_id: str
    caption_parts: list[str] = field(default_factory=list)
    raw_rows: list[tuple[list[tuple[str, int, int, bool]], bool]] = field(default_factory=list)
    current_row: list[tuple[str, int, int, bool]] | None = None
    in_thead: bool = False
    in_caption: bool = False
    cell_is_header: bool = False
    cell_colspan: int = 1
    cell_rowspan: int = 1
    cell_parts: list[str] | None = None


class _HTMLTableParser(HTMLParser):
    """Stateful parser extracting outermost and nested HTML tables cleanly."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.completed: list[_TableBuildState] = []
        self._stack: list[_TableBuildState] = []
        self._next_index = 0

    def _parse_span(self, value: str | None) -> int:
        if not value:
            return 1
        try:
            parsed = int(value.strip())
            return max(1, min(parsed, 50))
        except ValueError:
            return 1

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if t == "table":
            state = _TableBuildState(index=self._next_index, table_id=attr_map.get("id", ""))
            self._next_index += 1
            self._stack.append(state)
            return
        if not self._stack:
            return
        current = self._stack[-1]
        if t == "caption":
            current.in_caption = True
        elif t == "thead":
            current.in_thead = True
        elif t == "tr":
            current.current_row = []
        elif t in {"th", "td"}:
            if current.current_row is None:
                current.current_row = []
            current.cell_is_header = t == "th"
            current.cell_colspan = self._parse_span(attr_map.get("colspan"))
            current.cell_rowspan = self._parse_span(attr_map.get("rowspan"))
            current.cell_parts = []
        elif t == "br" and current.cell_parts is not None:
            current.cell_parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if not self._stack:
            return
        current = self._stack[-1]
        if t == "caption":
            current.in_caption = False
        elif t == "thead":
            current.in_thead = False
        elif t in {"th", "td"} and current.cell_parts is not None:
            text = clean_cell_text("".join(current.cell_parts))
            if current.current_row is None:
                current.current_row = []
            current.current_row.append(
                (text, current.cell_colspan, current.cell_rowspan, current.cell_is_header)
            )
            current.cell_parts = None
        elif t == "tr" and current.current_row is not None:
            if current.current_row:
                current.raw_rows.append((current.current_row, current.in_thead))
            current.current_row = None
        elif t == "table":
            finished = self._stack.pop()
            if finished.current_row:
                finished.raw_rows.append((finished.current_row, finished.in_thead))
            self.completed.append(finished)

    def handle_data(self, data: str) -> None:
        if not self._stack:
            return
        current = self._stack[-1]
        if current.in_caption:
            current.caption_parts.append(data)
        elif current.cell_parts is not None:
            current.cell_parts.append(data)


def _expand_grid(
    raw_rows: list[tuple[list[tuple[str, int, int, bool]], bool]],
) -> tuple[list[list[str]], list[bool]]:
    grid: list[list[str]] = []
    header_flags: list[bool] = []
    pending_spans: dict[tuple[int, int], str] = {}

    for row_idx, (cells, in_thead) in enumerate(raw_rows):
        row_values: list[str] = []
        col_idx = 0
        all_th = bool(cells) and all(is_th for _, _, _, is_th in cells)

        def _drain_pending() -> None:
            nonlocal col_idx
            while (row_idx, col_idx) in pending_spans:
                row_values.append(pending_spans.pop((row_idx, col_idx)))
                col_idx += 1

        for text, colspan, rowspan, _ in cells:
            _drain_pending()
            for c_off in range(colspan):
                row_values.append(text)
                for r_off in range(1, rowspan):
                    pending_spans[(row_idx + r_off, col_idx + c_off)] = text
            col_idx += colspan
        _drain_pending()

        grid.append(row_values)
        header_flags.append(in_thead or (row_idx == 0 and all_th))

    width = max((len(row) for row in grid), default=0)
    for row in grid:
        if len(row) < width:
            row.extend([""] * (width - len(row)))
    return grid, header_flags


def extract_tables(
    html: str,
    *,
    snake_case_headers: bool = True,
    min_rows: int = 1,
    min_columns: int = 1,
) -> list[ExtractedTable]:
    """Parse all HTML tables from ``html`` into normalized :class:`ExtractedTable` items."""
    parser = _HTMLTableParser()
    parser.feed(html)
    parser.close()

    tables: list[ExtractedTable] = []
    for raw in sorted(parser.completed, key=lambda t: t.index):
        grid, header_flags = _expand_grid(raw.raw_rows)
        if not grid:
            continue
        col_count = len(grid[0])
        if col_count < min_columns:
            continue

        if header_flags[0]:
            headers = normalize_headers(grid[0], snake_case=snake_case_headers)
            data_rows = grid[1:]
        else:
            headers = [f"col_{i + 1}" for i in range(col_count)]
            data_rows = grid

        if len(data_rows) < min_rows:
            continue

        tables.append(
            ExtractedTable(
                index=raw.index,
                headers=headers,
                rows=data_rows,
                caption=clean_cell_text("".join(raw.caption_parts)),
                table_id=raw.table_id,
            )
        )
    return tables


class TableExtractor(BaseExtractor):
    """Extractor converting HTML tables into :class:`ExtractedRecord` rows."""

    name = "table_extractor"

    def __init__(
        self,
        *,
        snake_case_headers: bool = True,
        min_rows: int = 1,
        min_columns: int = 1,
        table_index: int | None = None,
    ) -> None:
        super().__init__()
        self.snake_case_headers = snake_case_headers
        self.min_rows = min_rows
        self.min_columns = min_columns
        self.table_index = table_index

    def _extract_records(
        self, document: DocumentInput, warnings: list[str]
    ) -> list[ExtractedRecord]:
        tables = extract_tables(
            document.content,
            snake_case_headers=self.snake_case_headers,
            min_rows=self.min_rows,
            min_columns=self.min_columns,
        )
        if not tables:
            warnings.append("No matching HTML tables found")
            return []

        if self.table_index is not None:
            tables = [t for t in tables if t.index == self.table_index]

        records: list[ExtractedRecord] = []
        for table in tables:
            for row_idx, row in enumerate(table.to_records()):
                records.append(
                    ExtractedRecord(
                        data=row,
                        source_url=document.url,
                        extractor=self.name,
                        metadata={
                            "table_index": table.index,
                            "table_id": table.table_id,
                            "caption": table.caption,
                            "row_index": row_idx,
                        },
                    )
                )
        return records
