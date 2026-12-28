"""Deterministic JSONL, CSV, and Markdown exporters for extracted records."""

from __future__ import annotations

import csv
import io
import json
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


class ExportFormat(str, Enum):
    """Supported serialization formats for extracted record batches."""

    JSONL = "jsonl"
    CSV = "csv"
    MARKDOWN = "markdown"


@dataclass(frozen=True, slots=True)
class ExportConfig:
    """Formatting and safety options shared across exporters."""

    columns: tuple[str, ...] = ()
    sort_keys: bool = False
    escape_csv_formulas: bool = True
    empty_value: str = ""
    ensure_ascii: bool = False


def _resolve_columns(records: list[dict[str, Any]], config: ExportConfig) -> list[str]:
    if config.columns:
        return list(config.columns)
    seen: list[str] = []
    seen_set: set[str] = set()
    for record in records:
        keys = sorted(record.keys()) if config.sort_keys else list(record.keys())
        for key in keys:
            if key not in seen_set:
                seen_set.add(key)
                seen.append(key)
    return seen


def _stringify_cell(value: Any, config: ExportConfig) -> str:
    if value is None:
        return config.empty_value
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (dict, list, tuple)):
        return json.dumps(value, ensure_ascii=config.ensure_ascii, sort_keys=config.sort_keys)
    return str(value)


def _neutralize_formula(text: str) -> str:
    if text and text[0] in _FORMULA_PREFIXES:
        return "'" + text
    return text


def _escape_markdown_cell(text: str) -> str:
    return text.replace("\\", "\\\\").replace("|", "\\|").replace("\r\n", " ").replace("\n", " ")


def export_jsonl(
    records: list[dict[str, Any]],
    config: ExportConfig | None = None,
) -> str:
    """Serialize records as newline-delimited JSON (JSONL)."""
    cfg = config or ExportConfig()
    lines: list[str] = []
    for record in records:
        row = {col: record.get(col) for col in cfg.columns} if cfg.columns else record
        lines.append(
            json.dumps(
                row,
                ensure_ascii=cfg.ensure_ascii,
                sort_keys=cfg.sort_keys,
                default=str,
            )
        )
    return ("\n".join(lines) + "\n") if lines else ""


def export_csv(
    records: list[dict[str, Any]],
    config: ExportConfig | None = None,
) -> str:
    """Serialize records as RFC-4180 CSV with optional formula neutralization."""
    cfg = config or ExportConfig()
    columns = _resolve_columns(records, cfg)
    if not columns:
        return ""

    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(columns)
    for record in records:
        row: list[str] = []
        for col in columns:
            cell = _stringify_cell(record.get(col), cfg)
            if cfg.escape_csv_formulas:
                cell = _neutralize_formula(cell)
            row.append(cell)
        writer.writerow(row)
    return buffer.getvalue()


def export_markdown(
    records: list[dict[str, Any]],
    config: ExportConfig | None = None,
) -> str:
    """Serialize records as a GitHub-Flavored Markdown table."""
    cfg = config or ExportConfig()
    columns = _resolve_columns(records, cfg)
    if not columns:
        return "_No records._\n"

    header = "| " + " | ".join(_escape_markdown_cell(col) for col in columns) + " |"
    divider = "| " + " | ".join("---" for _ in columns) + " |"
    lines = [header, divider]
    for record in records:
        cells = [_escape_markdown_cell(_stringify_cell(record.get(col), cfg)) for col in columns]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


def export_records(
    records: list[dict[str, Any]],
    fmt: ExportFormat | str,
    config: ExportConfig | None = None,
) -> str:
    """Dispatch export to JSONL, CSV, or Markdown serializer."""
    resolved = fmt if isinstance(fmt, ExportFormat) else ExportFormat(fmt.lower())
    if resolved == ExportFormat.JSONL:
        return export_jsonl(records, config)
    if resolved == ExportFormat.CSV:
        return export_csv(records, config)
    if resolved == ExportFormat.MARKDOWN:
        return export_markdown(records, config)
    raise ValueError(f"Unsupported export format: {fmt!r}")


def write_export(
    records: list[dict[str, Any]],
    output_path: str | Path,
    fmt: ExportFormat | str | None = None,
    config: ExportConfig | None = None,
) -> Path:
    """Export records and write them as UTF-8 to ``output_path``."""
    path = Path(output_path)
    if fmt is None:
        suffix = path.suffix.lower().lstrip(".")
        mapping = {"jsonl": ExportFormat.JSONL, "ndjson": ExportFormat.JSONL, "csv": ExportFormat.CSV, "md": ExportFormat.MARKDOWN, "markdown": ExportFormat.MARKDOWN}
        if suffix not in mapping:
            raise ValueError(f"Cannot infer export format from extension: {path.suffix!r}")
        resolved_fmt: ExportFormat | str = mapping[suffix]
    else:
        resolved_fmt = fmt

    content = export_records(records, resolved_fmt, config)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path
