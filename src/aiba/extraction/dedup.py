"""Exact and fuzzy deduplication utilities for extracted web records."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Any
from urllib.parse import parse_qsl, urlencode, urldefrag, urlparse, urlunparse

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_SPACE_RE = re.compile(r"\s+")


class DedupStrategy(str, Enum):
    """Strategy used when resolving duplicate records."""

    KEEP_FIRST = "keep_first"
    KEEP_LAST = "keep_last"
    KEEP_RICHEST = "keep_richest"


def _normalize_scalar(value: Any) -> Any:
    if isinstance(value, str):
        return _SPACE_RE.sub(" ", value).strip().lower()
    if isinstance(value, list):
        return [_normalize_scalar(item) for item in value]
    if isinstance(value, dict):
        return {str(k).lower(): _normalize_scalar(v) for k, v in sorted(value.items())}
    return value


def _normalize_url(url: str) -> str:
    clean, _ = urldefrag(url.strip())
    parsed = urlparse(clean)
    if not parsed.scheme or not parsed.netloc:
        return _normalize_scalar(url)
    query = urlencode(sorted(parse_qsl(parsed.query, keep_blank_values=True)))
    path = parsed.path.rstrip("/") or "/"
    return urlunparse((parsed.scheme.lower(), parsed.netloc.lower(), path, "", query, ""))


def _record_richness(record: dict[str, Any]) -> tuple[int, int]:
    populated = 0
    chars = 0
    for value in record.values():
        if value is None or value == "" or value == []:
            continue
        populated += 1
        chars += len(str(value))
    return (populated, chars)


def _tokenize_fields(record: dict[str, Any], fields: tuple[str, ...]) -> set[str]:
    if fields:
        parts = [str(record.get(name, "")) for name in fields]
    else:
        parts = [str(v) for v in record.values() if v is not None]
    return set(_TOKEN_RE.findall(" ".join(parts).lower()))


def compute_fingerprint(
    record: dict[str, Any],
    *,
    key_fields: tuple[str, ...] = (),
    url_fields: tuple[str, ...] = ("url", "href", "link"),
) -> str:
    """Compute a deterministic SHA-256 fingerprint for a record."""
    selected_keys = key_fields or tuple(sorted(record.keys()))
    payload: dict[str, Any] = {}
    for key in selected_keys:
        if key not in record:
            continue
        value = record[key]
        if isinstance(value, str) and key.lower() in url_fields:
            payload[key] = _normalize_url(value)
        else:
            payload[key] = _normalize_scalar(value)
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()[:20]


@dataclass(frozen=True, slots=True)
class DedupConfig:
    """Configuration controlling exact and fuzzy record deduplication."""

    key_fields: tuple[str, ...] = ()
    fuzzy_fields: tuple[str, ...] = ()
    fuzzy_threshold: float | None = None
    strategy: DedupStrategy = DedupStrategy.KEEP_RICHEST
    merge_missing_fields: bool = False


@dataclass(slots=True)
class DedupReport:
    """Result of running :class:`RecordDeduplicator.deduplicate`."""

    unique_records: list[dict[str, Any]] = field(default_factory=list)
    input_count: int = 0
    exact_duplicates: int = 0
    fuzzy_duplicates: int = 0

    @property
    def removed_count(self) -> int:
        """Total number of duplicate records dropped or merged."""
        return self.exact_duplicates + self.fuzzy_duplicates

    def summary(self) -> dict[str, int]:
        """Return summary counters."""
        return {
            "input_count": self.input_count,
            "unique_count": len(self.unique_records),
            "exact_duplicates": self.exact_duplicates,
            "fuzzy_duplicates": self.fuzzy_duplicates,
            "removed_count": self.removed_count,
        }


class RecordDeduplicator:
    """Removes exact and near-duplicate records while optionally merging fields."""

    def __init__(self, config: DedupConfig | None = None) -> None:
        self.config = config or DedupConfig()
        if self.config.fuzzy_threshold is not None:
            if not 0.0 < self.config.fuzzy_threshold <= 1.0:
                raise ValueError("fuzzy_threshold must be in (0.0, 1.0]")

    def _resolve_conflict(
        self, existing: dict[str, Any], incoming: dict[str, Any]
    ) -> dict[str, Any]:
        if self.config.strategy == DedupStrategy.KEEP_FIRST:
            winner, loser = existing, incoming
        elif self.config.strategy == DedupStrategy.KEEP_LAST:
            winner, loser = incoming, existing
        else:
            if _record_richness(incoming) > _record_richness(existing):
                winner, loser = incoming, existing
            else:
                winner, loser = existing, incoming

        if not self.config.merge_missing_fields:
            return dict(winner)

        merged = dict(winner)
        for key, value in loser.items():
            current = merged.get(key)
            if (current is None or current == "" or current == []) and value not in (None, "", []):
                merged[key] = value
        return merged

    def _jaccard(self, a: set[str], b: set[str]) -> float:
        if not a and not b:
            return 0.0
        union = a | b
        return len(a & b) / len(union) if union else 0.0

    def deduplicate(self, records: list[dict[str, Any]]) -> DedupReport:
        """Deduplicate ``records`` and return a :class:`DedupReport`."""
        report = DedupReport(input_count=len(records))
        fingerprint_to_idx: dict[str, int] = {}
        fuzzy_tokens: list[set[str]] = []
        threshold = self.config.fuzzy_threshold

        for raw in records:
            fp = compute_fingerprint(raw, key_fields=self.config.key_fields)
            if fp in fingerprint_to_idx:
                idx = fingerprint_to_idx[fp]
                report.unique_records[idx] = self._resolve_conflict(
                    report.unique_records[idx], raw
                )
                if threshold is not None:
                    fuzzy_tokens[idx] = _tokenize_fields(
                        report.unique_records[idx], self.config.fuzzy_fields
                    )
                report.exact_duplicates += 1
                continue

            if threshold is not None:
                tokens = _tokenize_fields(raw, self.config.fuzzy_fields)
                matched_idx: int | None = None
                for idx, existing_tokens in enumerate(fuzzy_tokens):
                    if self._jaccard(tokens, existing_tokens) >= threshold:
                        matched_idx = idx
                        break
                if matched_idx is not None:
                    merged = self._resolve_conflict(report.unique_records[matched_idx], raw)
                    report.unique_records[matched_idx] = merged
                    fuzzy_tokens[matched_idx] = _tokenize_fields(
                        merged, self.config.fuzzy_fields
                    )
                    report.fuzzy_duplicates += 1
                    continue
                fuzzy_tokens.append(tokens)

            fingerprint_to_idx[fp] = len(report.unique_records)
            report.unique_records.append(dict(raw))

        return report
