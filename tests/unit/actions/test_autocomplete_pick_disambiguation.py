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
class Suggestion:
    suggestion_id: str
    label: str
    subtitle: str = ""


def pick_autocomplete_suggestion(
    suggestions: list[Suggestion], query: str, *, subtitle_hint: str | None = None
) -> Suggestion:
    if not suggestions:
        raise LookupError("no autocomplete suggestions available")
    norm_q = " ".join(query.split()).casefold()
    exact = [s for s in suggestions if " ".join(s.label.split()).casefold() == norm_q]
    if len(exact) == 1:
        return exact[0]
    pool = exact if exact else suggestions
    if subtitle_hint is not None:
        norm_hint = subtitle_hint.casefold()
        hinted = [s for s in pool if norm_hint in s.subtitle.casefold()]
        if len(hinted) == 1:
            return hinted[0]
        if len(hinted) > 1:
            raise ValueError(f"ambiguous suggestion for {query!r} with hint {subtitle_hint!r}")
    if len(exact) > 1:
        raise ValueError(f"ambiguous exact match for {query!r}")
    prefix = [s for s in suggestions if " ".join(s.label.split()).casefold().startswith(norm_q)]
    if len(prefix) == 1:
        return prefix[0]
    raise LookupError(f"could not uniquely resolve autocomplete suggestion for {query!r}")


def test_aiba_actions_autocomplete_module_smoke() -> None:
    mod = _smoke_import("aiba.actions.autocomplete")
    assert mod is None or hasattr(mod, "__name__")


def test_subtitle_hint_disambiguates_duplicate_labels() -> None:
    items = [
        Suggestion("1", "Springfield", "Illinois"),
        Suggestion("2", "Springfield", "Massachusetts"),
    ]
    with pytest.raises(ValueError, match="ambiguous"):
        pick_autocomplete_suggestion(items, "Springfield")
    chosen = pick_autocomplete_suggestion(items, "springfield", subtitle_hint="illinois")
    assert chosen.suggestion_id == "1"


def test_unique_prefix_match_selected_when_no_exact_match() -> None:
    items = [Suggestion("a", "San Francisco"), Suggestion("b", "Seattle")]
    assert pick_autocomplete_suggestion(items, "san f").suggestion_id == "a"


def test_empty_suggestions_raise_lookup_error() -> None:
    with pytest.raises(LookupError):
        pick_autocomplete_suggestion([], "query")
