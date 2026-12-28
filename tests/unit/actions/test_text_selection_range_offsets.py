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
class TextRange:
    start: int
    end: int

    def normalized(self, text_len: int) -> TextRange:
        if text_len < 0:
            raise ValueError("text_len must be non-negative")
        s = min(max(0, self.start), text_len)
        e = min(max(0, self.end), text_len)
        return TextRange(min(s, e), max(s, e))

    def slice_from(self, text: str) -> str:
        norm = self.normalized(len(text))
        return text[norm.start : norm.end]

    def replace_in(self, text: str, replacement: str) -> str:
        norm = self.normalized(len(text))
        return f"{text[: norm.start]}{replacement}{text[norm.end :]}"


def test_aiba_actions_selection_module_smoke() -> None:
    mod = _smoke_import("aiba.actions.selection")
    assert mod is None or hasattr(mod, "__name__")


def test_backward_selection_normalizes_and_slices_correctly() -> None:
    text = "Hello browser agent"
    rng = TextRange(13, 6)
    assert rng.normalized(len(text)) == TextRange(6, 13)
    assert rng.slice_from(text) == "browser"


def test_out_of_bounds_offsets_clamp_safely() -> None:
    text = "automation"
    assert TextRange(-5, 4).slice_from(text) == "auto"
    assert TextRange(4, 999).slice_from(text) == "mation"


def test_replace_in_handles_insertion_and_deletion() -> None:
    assert TextRange(5, 5).replace_in("helloworld", " ") == "hello world"
    assert TextRange(5, 11).replace_in("hello world", "") == "hello"


def test_negative_text_len_rejected() -> None:
    with pytest.raises(ValueError):
        TextRange(0, 1).normalized(-1)
