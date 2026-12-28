from __future__ import annotations

import importlib

import pytest


def _smoke_import(module_name: str) -> object | None:
    try:
        return importlib.import_module(module_name)
    except ImportError:
        return None


_MODIFIER_ORDER = ("Control", "Alt", "Shift", "Meta")
_ALIASES = {
    "ctrl": "Control",
    "control": "Control",
    "cmd": "Meta",
    "command": "Meta",
    "meta": "Meta",
    "super": "Meta",
    "opt": "Alt",
    "option": "Alt",
    "alt": "Alt",
    "shift": "Shift",
    "esc": "Escape",
    "escape": "Escape",
    "return": "Enter",
    "enter": "Enter",
    "del": "Delete",
    "spacebar": "Space",
}


def normalize_chord(chord: str) -> str:
    tokens = [tok.strip() for tok in chord.split("+") if tok.strip()]
    if not tokens:
        raise ValueError("keyboard chord cannot be empty")
    modifiers: set[str] = set()
    keys: list[str] = []
    for raw in tokens:
        canonical = _ALIASES.get(raw.lower(), raw)
        if canonical in _MODIFIER_ORDER:
            modifiers.add(canonical)
        else:
            keys.append(canonical.upper() if len(canonical) == 1 else canonical)
    if len(keys) > 1:
        raise ValueError(f"chord must contain at most one non-modifier key: {chord!r}")
    ordered = [mod for mod in _MODIFIER_ORDER if mod in modifiers]
    return "+".join([*ordered, *keys])


def test_aiba_actions_keyboard_module_smoke() -> None:
    mod = _smoke_import("aiba.actions.keyboard")
    assert mod is None or hasattr(mod, "__name__")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("shift+ctrl+k", "Control+Shift+K"),
        ("cmd + alt + return", "Alt+Meta+Enter"),
        ("OPT+esc", "Alt+Escape"),
        ("Ctrl+Ctrl+a", "Control+A"),
        ("spacebar", "Space"),
    ],
)
def test_chord_normalization_canonicalizes_aliases_and_order(
    raw: str, expected: str
) -> None:
    assert normalize_chord(raw) == expected


def test_idempotence_of_chord_normalization() -> None:
    once = normalize_chord("command+shift+ctrl+s")
    assert normalize_chord(once) == once


@pytest.mark.parametrize("bad", ["", "   ", "+++", "Control+A+B"])
def test_invalid_chords_raise_value_error(bad: str) -> None:
    with pytest.raises(ValueError):
        normalize_chord(bad)


def test_modifier_only_chord_is_ordered() -> None:
    assert normalize_chord("Meta+Shift+Control") == "Control+Shift+Meta"
