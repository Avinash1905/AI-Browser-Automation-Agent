"""HTML meta-tag, OpenGraph, Twitter Card, and JSON-LD structured data parser."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin

from aiba.extraction.base import BaseExtractor, DocumentInput, ExtractedRecord


@dataclass(slots=True)
class PageMetadata:
    """Structured metadata harvested from an HTML document head/body."""

    title: str = ""
    description: str = ""
    canonical_url: str = ""
    language: str = ""
    meta: dict[str, str] = field(default_factory=dict)
    open_graph: dict[str, str] = field(default_factory=dict)
    twitter: dict[str, str] = field(default_factory=dict)
    json_ld: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def find_json_ld_by_type(self, schema_type: str) -> list[dict[str, Any]]:
        """Return JSON-LD objects matching ``@type`` (case-insensitive)."""
        target = schema_type.lower()
        matches: list[dict[str, Any]] = []
        for item in self.json_ld:
            raw_type = item.get("@type", "")
            if isinstance(raw_type, str) and raw_type.lower() == target:
                matches.append(item)
            elif isinstance(raw_type, list) and any(
                isinstance(t, str) and t.lower() == target for t in raw_type
            ):
                matches.append(item)
        return matches

    def best_title(self) -> str:
        """Return highest-priority title across OpenGraph, Twitter, and HTML."""
        return self.open_graph.get("title") or self.twitter.get("title") or self.title

    def best_description(self) -> str:
        """Return highest-priority description across meta, OpenGraph, and Twitter."""
        return (
            self.description
            or self.open_graph.get("description")
            or self.twitter.get("description")
            or ""
        )

    def to_dict(self) -> dict[str, Any]:
        """Serialize metadata to a plain dictionary."""
        return {
            "title": self.title,
            "description": self.description,
            "canonical_url": self.canonical_url,
            "language": self.language,
            "meta": dict(self.meta),
            "open_graph": dict(self.open_graph),
            "twitter": dict(self.twitter),
            "json_ld": list(self.json_ld),
        }


def _flatten_json_ld(payload: Any) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    if isinstance(payload, list):
        for entry in payload:
            items.extend(_flatten_json_ld(entry))
    elif isinstance(payload, dict):
        graph = payload.get("@graph")
        if isinstance(graph, list):
            for entry in graph:
                items.extend(_flatten_json_ld(entry))
        else:
            items.append(payload)
    return items


class _MetadataHTMLParser(HTMLParser):
    """Lightweight parser for title, meta, canonical links, and JSON-LD scripts."""

    def __init__(self, base_url: str = "") -> None:
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self.metadata = PageMetadata()
        self._in_title = False
        self._title_parts: list[str] = []
        self._in_json_ld = False
        self._json_ld_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        attr_map = {k.lower(): (v or "").strip() for k, v in attrs}

        if t == "html" and attr_map.get("lang") and not self.metadata.language:
            self.metadata.language = attr_map["lang"]
        elif t == "title":
            self._in_title = True
        elif t == "link":
            rel_tokens = set(attr_map.get("rel", "").lower().split())
            href = attr_map.get("href", "")
            if "canonical" in rel_tokens and href and not self.metadata.canonical_url:
                self.metadata.canonical_url = (
                    urljoin(self.base_url, href) if self.base_url else href
                )
        elif t == "meta":
            self._capture_meta(attr_map)
        elif t == "script":
            script_type = attr_map.get("type", "").lower().split(";")[0].strip()
            if script_type == "application/ld+json":
                self._in_json_ld = True
                self._json_ld_parts = []

    def _capture_meta(self, attr_map: dict[str, str]) -> None:
        content = attr_map.get("content", "")
        if not content:
            return
        prop = attr_map.get("property", "").lower()
        name = attr_map.get("name", "").lower()
        key = prop or name
        if not key:
            return

        if key.startswith("og:"):
            self.metadata.open_graph[key[3:]] = content
        elif key.startswith("twitter:"):
            self.metadata.twitter[key[8:]] = content
        else:
            self.metadata.meta[key] = content
            if key == "description" and not self.metadata.description:
                self.metadata.description = content

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "title" and self._in_title:
            self._in_title = False
            title = " ".join("".join(self._title_parts).split())
            if title and not self.metadata.title:
                self.metadata.title = title
        elif t == "script" and self._in_json_ld:
            self._in_json_ld = False
            raw = "".join(self._json_ld_parts).strip()
            if not raw:
                return
            try:
                parsed = json.loads(raw)
                self.metadata.json_ld.extend(_flatten_json_ld(parsed))
            except json.JSONDecodeError as exc:
                self.metadata.warnings.append(f"Invalid JSON-LD skipped: {exc.msg}")

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self._title_parts.append(data)
        elif self._in_json_ld:
            self._json_ld_parts.append(data)


def parse_metadata(html: str, *, base_url: str = "") -> PageMetadata:
    """Parse HTML metadata and JSON-LD blocks into :class:`PageMetadata`."""
    parser = _MetadataHTMLParser(base_url=base_url)
    parser.feed(html)
    parser.close()
    return parser.metadata


class MetadataExtractor(BaseExtractor):
    """Extractor emitting structured page metadata and JSON-LD as one record."""

    name = "metadata_extractor"

    def __init__(self, *, schema_type_filter: str | None = None) -> None:
        super().__init__()
        self.schema_type_filter = schema_type_filter

    def _extract_records(
        self, document: DocumentInput, warnings: list[str]
    ) -> list[ExtractedRecord]:
        meta = parse_metadata(document.content, base_url=document.url)
        warnings.extend(meta.warnings)

        if self.schema_type_filter:
            items = meta.find_json_ld_by_type(self.schema_type_filter)
            return [
                ExtractedRecord(
                    data=item,
                    source_url=document.url,
                    extractor=self.name,
                    metadata={"source": "json_ld", "type": self.schema_type_filter},
                )
                for item in items
            ]

        return [
            ExtractedRecord(
                data=meta.to_dict(),
                source_url=document.url,
                extractor=self.name,
                metadata={"json_ld_count": len(meta.json_ld)},
            )
        ]
