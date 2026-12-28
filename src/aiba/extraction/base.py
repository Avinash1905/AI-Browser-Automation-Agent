"""Core extractor protocol, schema definitions, and result containers."""

from __future__ import annotations

import abc
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Protocol


class FieldType(str, Enum):
    """Supported logical types for extracted record fields."""

    STRING = "string"
    INTEGER = "integer"
    FLOAT = "float"
    BOOLEAN = "boolean"
    URL = "url"
    DATE = "date"
    CURRENCY = "currency"
    LIST = "list"


class ExtractionError(RuntimeError):
    """Raised when extraction fails unrecoverably or violates a required schema."""


@dataclass(frozen=True, slots=True)
class FieldSpec:
    """Declarative specification for one field in an :class:`ExtractionSchema`."""

    name: str
    field_type: FieldType = FieldType.STRING
    required: bool = False
    default: Any = None
    description: str = ""
    aliases: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """Serialize field specification."""
        return {
            "name": self.name,
            "type": self.field_type.value,
            "required": self.required,
            "default": self.default,
            "description": self.description,
            "aliases": list(self.aliases),
        }


@dataclass(frozen=True, slots=True)
class ExtractionSchema:
    """Ordered schema describing the expected shape of extracted records."""

    name: str
    fields: tuple[FieldSpec, ...]
    allow_extra: bool = True

    def field_names(self) -> tuple[str, ...]:
        """Return ordered canonical field names."""
        return tuple(spec.name for spec in self.fields)

    def required_fields(self) -> tuple[str, ...]:
        """Return names of all required fields."""
        return tuple(spec.name for spec in self.fields if spec.required)

    def validate_record(self, record: dict[str, Any]) -> list[str]:
        """Return validation error messages for a candidate record dictionary."""
        errors: list[str] = []
        known = {spec.name for spec in self.fields}
        for spec in self.fields:
            if spec.required:
                value = record.get(spec.name)
                if value is None or (isinstance(value, str) and not value.strip()):
                    errors.append(f"Missing required field {spec.name!r}")
        if not self.allow_extra:
            extras = sorted(set(record) - known)
            if extras:
                errors.append(f"Unexpected extra fields: {', '.join(extras)}")
        return errors

    def to_dict(self) -> dict[str, Any]:
        """Serialize schema definition."""
        return {
            "name": self.name,
            "allow_extra": self.allow_extra,
            "fields": [f.to_dict() for f in self.fields],
        }


@dataclass(frozen=True, slots=True)
class DocumentInput:
    """Source HTML or text document passed to an extractor."""

    content: str
    url: str = ""
    content_type: str = "text/html"
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ExtractedRecord:
    """Single extracted entity with provenance metadata."""

    data: dict[str, Any]
    source_url: str = ""
    extractor: str = ""
    confidence: float = 1.0
    metadata: dict[str, Any] = field(default_factory=dict)

    def get(self, key: str, default: Any = None) -> Any:
        """Convenience accessor into ``data``."""
        return self.data.get(key, default)

    def to_dict(self) -> dict[str, Any]:
        """Serialize record including provenance."""
        return {
            "data": dict(self.data),
            "source_url": self.source_url,
            "extractor": self.extractor,
            "confidence": self.confidence,
            "metadata": dict(self.metadata),
        }


@dataclass(slots=True)
class ExtractionResult:
    """Aggregated outcome returned by an extractor run."""

    extractor: str
    source_url: str = ""
    records: list[ExtractedRecord] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    duration_ms: float = 0.0
    metadata: dict[str, Any] = field(default_factory=dict)
    timestamp: float = field(default_factory=time.time)

    @property
    def ok(self) -> bool:
        """Return True when extraction completed without fatal errors."""
        return len(self.errors) == 0

    def rows(self) -> list[dict[str, Any]]:
        """Return raw data dictionaries for all extracted records."""
        return [record.data for record in self.records]

    def summary(self) -> dict[str, Any]:
        """Return concise extraction telemetry."""
        return {
            "extractor": self.extractor,
            "source_url": self.source_url,
            "record_count": len(self.records),
            "warning_count": len(self.warnings),
            "error_count": len(self.errors),
            "duration_ms": round(self.duration_ms, 2),
        }


class Extractor(Protocol):
    """Protocol implemented by all structured document extractors."""

    name: str

    def extract(self, document: DocumentInput) -> ExtractionResult:
        """Extract structured records from ``document``."""


class BaseExtractor(abc.ABC):
    """Abstract base class wrapping extraction with timing and error capture."""

    name: str = "base"

    def __init__(self, schema: ExtractionSchema | None = None) -> None:
        self.schema = schema

    def extract(self, document: DocumentInput) -> ExtractionResult:
        """Run :meth:`_extract_records` with timing and optional schema checks."""
        started = time.perf_counter()
        warnings: list[str] = []
        errors: list[str] = []
        records: list[ExtractedRecord] = []
        try:
            raw_records = self._extract_records(document, warnings)
            for item in raw_records:
                if self.schema is not None:
                    issues = self.schema.validate_record(item.data)
                    if issues:
                        warnings.extend(issues)
                        continue
                records.append(item)
        except ExtractionError as exc:
            errors.append(str(exc))
        except Exception as exc:
            errors.append(f"{type(exc).__name__}: {exc}")

        duration_ms = (time.perf_counter() - started) * 1000.0
        return ExtractionResult(
            extractor=self.name,
            source_url=document.url,
            records=records,
            warnings=warnings,
            errors=errors,
            duration_ms=duration_ms,
        )

    @abc.abstractmethod
    def _extract_records(
        self, document: DocumentInput, warnings: list[str]
    ) -> list[ExtractedRecord]:
        """Subclasses implement parsing logic and return extracted records."""
