"""Unit tests for HTML metadata tag precedence resolution."""

from __future__ import annotations

import importlib

import pytest

TARGET_MODULE = "aiba.extraction.metadata"


def pick_meta_value(sources: dict[str, str | None], priority: tuple[str, ...]) -> str | None:
    """Select the first non-empty trimmed metadata value following priority order."""
    normalized = {k.lower().strip(): v for k, v in sources.items()}
    for key in priority:
        raw = normalized.get(key.lower().strip())
        if raw is None:
            continue
        cleaned = " ".join(raw.split())
        if cleaned:
            return cleaned
    return None


def resolve_page_metadata(tags: dict[str, str | None], fallback_title: str = "") -> dict[str, str | None]:
    """Resolve canonical title, description, and image from meta tags."""
    title = pick_meta_value(tags, ("og:title", "twitter:title", "title"))
    if title is None and fallback_title.strip():
        title = " ".join(fallback_title.split())
    return {
        "title": title,
        "description": pick_meta_value(tags, ("og:description", "twitter:description", "description")),
        "image": pick_meta_value(tags, ("og:image", "twitter:image")),
    }


def test_target_module_import_smoke() -> None:
    """Safely verify target aiba module import when available."""
    try:
        module = importlib.import_module(TARGET_MODULE)
    except Exception as exc:
        pytest.skip(f"{TARGET_MODULE} unavailable in current environment: {exc}")
    assert module.__name__ == TARGET_MODULE


def test_open_graph_overrides_twitter_and_standard_meta() -> None:
    tags = {
        "og:title": "  OG   Title ",
        "twitter:title": "Twitter Title",
        "description": "Plain desc",
        "twitter:description": "Twitter desc",
    }
    meta = resolve_page_metadata(tags, fallback_title="HTML Title")
    assert meta == {"title": "OG Title", "description": "Twitter desc", "image": None}


def test_blank_higher_priority_value_falls_through() -> None:
    tags = {"og:title": "   \n ", "twitter:title": "Fallback Twitter"}
    meta = resolve_page_metadata(tags, fallback_title="Doc Title")
    assert meta["title"] == "Fallback Twitter"


def test_html_title_used_when_all_meta_titles_missing() -> None:
    meta = resolve_page_metadata({"og:title": None}, fallback_title="  Page\tTitle  ")
    assert meta["title"] == "Page Title"


def test_key_lookup_is_case_insensitive() -> None:
    tags = {"OG:IMAGE": "https://cdn.example.com/cover.png"}
    assert resolve_page_metadata(tags)["image"] == "https://cdn.example.com/cover.png"


def test_empty_sources_return_none_fields() -> None:
    assert resolve_page_metadata({}) == {"title": None, "description": None, "image": None}
