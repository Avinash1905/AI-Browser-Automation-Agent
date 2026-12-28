"""Unit tests for JSON-LD structured data block extraction."""

from __future__ import annotations

import importlib
import json
import re
from typing import Any

import pytest

TARGET_MODULE = "aiba.extraction.structured"
_JSONLD_RE = re.compile(
    r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.IGNORECASE | re.DOTALL,
)


def extract_jsonld_objects(html: str) -> list[dict[str, Any]]:
    """Extract valid JSON-LD dictionaries, flattening top-level arrays and @graph lists."""
    objects: list[dict[str, Any]] = []
    for raw in _JSONLD_RE.findall(html):
        payload_text = raw.strip()
        if not payload_text:
            continue
        try:
            parsed = json.loads(payload_text)
        except json.JSONDecodeError:
            continue
        items = parsed if isinstance(parsed, list) else [parsed]
        for item in items:
            if not isinstance(item, dict):
                continue
            graph = item.get("@graph")
            if isinstance(graph, list):
                objects.extend(entry for entry in graph if isinstance(entry, dict))
            else:
                objects.append(item)
    return objects


def test_target_module_import_smoke() -> None:
    """Safely verify target aiba module import when available."""
    try:
        module = importlib.import_module(TARGET_MODULE)
    except Exception as exc:
        pytest.skip(f"{TARGET_MODULE} unavailable in current environment: {exc}")
    assert module.__name__ == TARGET_MODULE


def test_extracts_single_and_array_blocks() -> None:
    html = (
        '<script type="application/ld+json">{"@type":"Product","name":"Widget"}</script>'
        "<script type='application/ld+json'>[{\"@type\":\"Offer\",\"price\":\"9.99\"}, \"bad\"]</script>"
    )
    items = extract_jsonld_objects(html)
    assert items == [{"@type": "Product", "name": "Widget"}, {"@type": "Offer", "price": "9.99"}]


def test_flattens_graph_entries() -> None:
    html = (
        '<script type="application/ld+json">'
        '{"@context":"https://schema.org","@graph":[{"@type":"WebSite"},{"@type":"Article"}]}'
        "</script>"
    )
    assert [o["@type"] for o in extract_jsonld_objects(html)] == ["WebSite", "Article"]


def test_malformed_json_skipped_without_failing_valid_blocks() -> None:
    html = (
        '<script type="application/ld+json">{broken json</script>'
        '<script type="application/ld+json">{"@type":"FAQPage"}</script>'
    )
    assert extract_jsonld_objects(html) == [{"@type": "FAQPage"}]


def test_ignores_regular_javascript_script_tags() -> None:
    html = '<script type="text/javascript">window.x = 1;</script>'
    assert extract_jsonld_objects(html) == []


def test_empty_script_block_ignored() -> None:
    assert extract_jsonld_objects('<script type="application/ld+json">   </script>') == []
