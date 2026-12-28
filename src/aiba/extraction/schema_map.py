"""Field mapping and type coercion pipeline for extracted records."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from urllib.parse import urljoin, urlparse

from aiba.extraction.base import ExtractionSchema, FieldSpec, FieldType

_NUMBER_RE = re.compile(r"[-+]?\d[\d,]*(?:\.\d+)?")
_DATE_FORMATS: tuple[str, ...] = (
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%d/%m/%Y",
    "%m/%d/%Y",
    "%b %d, %Y",
    "%B %d, %Y",
    "%d %b %Y",
    "%d %B %Y",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%dT%H:%M:%SZ",
)
_TRUE_VALUES = frozenset({"true", "1", "yes", "y", "on", "in stock", "available"})
_FALSE_VALUES = frozenset({"false", "0", "no", "n", "off", "out of stock", "unavailable"})


def lookup_path(data: dict[str, Any], path: str) -> tuple[bool, Any]:
    """Resolve a dotted key path inside nested dictionaries."""
    if path in data:
        return True, data[path]
    current: Any = data
    for part in path.split("."):
        if isinstance(current, dict) and part in current:
            current = current[part]
        else:
            return False, None
    return True, current


def _parse_number(value: Any) -> float:
    if isinstance(value, bool):
        raise ValueError(f"Cannot coerce bool {value!r} to number")
    if isinstance(value, (int, float)):
        return float(value)
    match = _NUMBER_RE.search(str(value))
    if not match:
        raise ValueError(f"No numeric token found in {value!r}")
    return float(match.group(0).replace(",", ""))


def coerce_value(value: Any, field_type: FieldType, *, base_url: str = "") -> Any:
    """Coerce ``value`` to the target :class:`FieldType`."""
    if value is None:
        return None

    if field_type == FieldType.STRING:
        return " ".join(str(value).split())
    if field_type == FieldType.INTEGER:
        return int(round(_parse_number(value)))
    if field_type == FieldType.FLOAT:
        return _parse_number(value)
    if field_type == FieldType.CURRENCY:
        return round(_parse_number(value), 2)
    if field_type == FieldType.BOOLEAN:
        if isinstance(value, bool):
            return value
        normalized = str(value).strip().lower()
        if normalized in _TRUE_VALUES:
            return True
        if normalized in _FALSE_VALUES:
            return False
        raise ValueError(f"Cannot coerce {value!r} to boolean")
    if field_type == FieldType.DATE:
        if isinstance(value, datetime):
            return value.date().isoformat()
        text = str(value).strip()
        try:
            return datetime.fromisoformat(text.replace("Z", "+00:00")).date().isoformat()
        except ValueError:
            pass
        for fmt in _DATE_FORMATS:
            try:
                return datetime.strptime(text, fmt).date().isoformat()
            except ValueError:
                continue
        raise ValueError(f"Unrecognized date format: {value!r}")
    if field_type == FieldType.URL:
        raw = str(value).strip()
        resolved = urljoin(base_url, raw) if base_url else raw
        parsed = urlparse(resolved)
        if not parsed.scheme or not parsed.netloc:
            raise ValueError(f"Invalid URL: {value!r}")
        return resolved
    if field_type == FieldType.LIST:
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        if isinstance(value, tuple):
            return [str(item).strip() for item in value if str(item).strip()]
        return [part.strip() for part in str(value).split(",") if part.strip()]

    return value


@dataclass(frozen=True, slots=True)
class FieldMapping:
    """Mapping directive linking one or more source keys to a target schema field."""

    target: str
    sources: tuple[str, ...]
    field_type: FieldType = FieldType.STRING
    required: bool = False
    default: Any = None
    transform: Callable[[Any], Any] | None = None


@dataclass(slots=True)
class MappingReport:
    """Coerced record along with field-level warnings and missing required keys."""

    record: dict[str, Any]
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    source_used: dict[str, str] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        """Return True if all required fields mapped and coerced cleanly."""
        return len(self.errors) == 0


class SchemaMapper:
    """Transforms loosely structured records into typed schema-conformant dicts."""

    def __init__(
        self,
        mappings: list[FieldMapping],
        *,
        strict: bool = False,
        base_url: str = "",
    ) -> None:
        self.mappings = list(mappings)
        self.strict = strict
        self.base_url = base_url

    @classmethod
    def from_schema(
        cls,
        schema: ExtractionSchema,
        *,
        strict: bool = False,
        base_url: str = "",
    ) -> SchemaMapper:
        """Build a :class:`SchemaMapper` directly from an :class:`ExtractionSchema`."""
        mappings: list[FieldMapping] = []
        for spec in schema.fields:
            sources = cls._sources_for_spec(spec)
            mappings.append(
                FieldMapping(
                    target=spec.name,
                    sources=sources,
                    field_type=spec.field_type,
                    required=spec.required,
                    default=spec.default,
                )
            )
        return cls(mappings, strict=strict, base_url=base_url)

    @staticmethod
    def _sources_for_spec(spec: FieldSpec) -> tuple[str, ...]:
        lower_name = spec.name.lower()
        candidates = [spec.name, lower_name, *spec.aliases]
        deduped: list[str] = []
        for name in candidates:
            if name not in deduped:
                deduped.append(name)
        return tuple(deduped)

    def map_record(self, raw: dict[str, Any]) -> MappingReport:
        """Map and coerce a single record dictionary."""
        output: dict[str, Any] = {}
        warnings: list[str] = []
        errors: list[str] = []
        source_used: dict[str, str] = {}

        lower_index = {k.lower(): k for k in raw}

        for rule in self.mappings:
            found = False
            value: Any = None
            matched_key = ""
            for source in rule.sources:
                hit, candidate = lookup_path(raw, source)
                if not hit and source.lower() in lower_index:
                    real_key = lower_index[source.lower()]
                    hit, candidate = True, raw[real_key]
                    source = real_key
                if hit and candidate is not None and candidate != "":
                    found = True
                    value = candidate
                    matched_key = source
                    break

            if not found:
                if rule.required and rule.default is None:
                    errors.append(f"Missing required field {rule.target!r}")
                output[rule.target] = rule.default
                continue

            source_used[rule.target] = matched_key
            try:
                if rule.transform is not None:
                    value = rule.transform(value)
                coerced = coerce_value(value, rule.field_type, base_url=self.base_url)
                output[rule.target] = coerced
            except ValueError as exc:
                msg = f"Field {rule.target!r} coercion failed ({matched_key}={value!r}): {exc}"
                if self.strict or rule.required:
                    errors.append(msg)
                else:
                    warnings.append(msg)
                output[rule.target] = rule.default

        return MappingReport(
            record=output, warnings=warnings, errors=errors, source_used=source_used
        )

    def map_many(self, rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[MappingReport]]:
        """Map a batch of records, returning valid rows and per-row reports."""
        valid: list[dict[str, Any]] = []
        reports: list[MappingReport] = []
        for row in rows:
            report = self.map_record(row)
            reports.append(report)
            if report.ok or not self.strict:
                valid.append(report.record)
        return valid, reports
