"""Keyboard typing, key press, and shortcut chord dispatch handlers."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any

from aiba.actions.base import (
    ActionContext,
    ActionKind,
    ActionResult,
    ActionSpec,
    ActionValidationError,
)

KEY_ALIASES: dict[str, str] = {
    "ctrl": "Control",
    "control": "Control",
    "cmd": "Meta",
    "command": "Meta",
    "meta": "Meta",
    "super": "Meta",
    "alt": "Alt",
    "option": "Alt",
    "shift": "Shift",
    "enter": "Enter",
    "return": "Enter",
    "esc": "Escape",
    "escape": "Escape",
    "tab": "Tab",
    "space": " ",
    "backspace": "Backspace",
    "delete": "Delete",
    "del": "Delete",
    "up": "ArrowUp",
    "down": "ArrowDown",
    "left": "ArrowLeft",
    "right": "ArrowRight",
    "home": "Home",
    "end": "End",
    "pageup": "PageUp",
    "pagedown": "PageDown",
}

MODIFIER_KEYS = frozenset({"Control", "Meta", "Alt", "Shift"})


def normalize_key(key: str) -> str:
    """Normalize a key name or alias to its canonical Web/Playwright identifier."""
    stripped = key.strip()
    if not stripped:
        raise ActionValidationError("Key name must be non-empty.")
    lower = stripped.lower()
    if lower in KEY_ALIASES:
        return KEY_ALIASES[lower]
    if len(stripped) == 1:
        return stripped
    if lower.startswith("f") and lower[1:].isdigit():
        num = int(lower[1:])
        if 1 <= num <= 24:
            return f"F{num}"
    return stripped


@dataclass(frozen=True, slots=True)
class KeyChord:
    """Parsed keyboard shortcut combining optional modifiers and a primary key."""

    modifiers: tuple[str, ...]
    key: str

    def to_playwright_string(self) -> str:
        return "+".join((*self.modifiers, self.key))

    def to_dict(self) -> dict[str, Any]:
        return {"modifiers": list(self.modifiers), "key": self.key, "chord": self.to_playwright_string()}


def parse_shortcut(chord: str) -> KeyChord:
    """Parse a shortcut expression such as ``'Ctrl+Shift+K'`` into a :class:`KeyChord`."""
    parts = [p.strip() for p in chord.split("+") if p.strip()]
    if not parts:
        raise ActionValidationError(f"Invalid empty shortcut chord: {chord!r}")
    normalized = [normalize_key(p) for p in parts]
    modifiers: list[str] = []
    primary_keys: list[str] = []
    for key in normalized:
        if key in MODIFIER_KEYS:
            if key not in modifiers:
                modifiers.append(key)
        else:
            primary_keys.append(key)
    if len(primary_keys) != 1:
        raise ActionValidationError(
            f"Shortcut '{chord}' must specify exactly one non-modifier key, got {primary_keys}."
        )
    return KeyChord(modifiers=tuple(modifiers), key=primary_keys[0])


class TypeTextHandler:
    """Types or fills text into a target element with optional clearing and delay."""

    async def handle(self, spec: ActionSpec, ctx: ActionContext) -> ActionResult:
        selector = spec.require_selector()
        text = spec.require_param("text")
        if not isinstance(text, str):
            raise ActionValidationError("Parameter 'text' must be a string.", action_id=spec.action_id)
        clear = bool(spec.params.get("clear", True))
        delay_ms = int(spec.params.get("delay_ms", 0))
        press_enter = bool(spec.params.get("press_enter", False))
        timeout_ms = ctx.resolve_timeout(spec)

        if delay_ms > 0:
            if clear:
                await ctx.driver.fill(selector, "", timeout_ms=timeout_ms)
            buffer = ""
            for ch in text:
                buffer += ch
                await ctx.driver.fill(selector, buffer, timeout_ms=timeout_ms)
                await asyncio.sleep(delay_ms / 1000.0)
        else:
            await ctx.driver.fill(selector, text, timeout_ms=timeout_ms)

        if press_enter:
            await ctx.driver.press("Enter", selector=selector)

        return ActionResult.success(
            spec,
            data={
                "selector": selector,
                "length": len(text),
                "redacted": spec.sensitive,
                "pressed_enter": press_enter,
            },
        )


class KeyPressHandler:
    """Dispatches a single normalized key press globally or against a selector."""

    async def handle(self, spec: ActionSpec, ctx: ActionContext) -> ActionResult:
        raw_key = spec.require_param("key")
        key = normalize_key(str(raw_key))
        repeat = int(spec.params.get("repeat", 1))
        if repeat <= 0 or repeat > 50:
            raise ActionValidationError(f"repeat must be between 1 and 50, got {repeat}")
        for _ in range(repeat):
            await ctx.driver.press(key, selector=spec.selector)
        return ActionResult.success(
            spec,
            data={"key": key, "repeat": repeat, "selector": spec.selector},
        )


class ShortcutHandler:
    """Parses and dispatches a modifier+key shortcut chord."""

    async def handle(self, spec: ActionSpec, ctx: ActionContext) -> ActionResult:
        raw_shortcut = str(spec.require_param("shortcut"))
        chord = parse_shortcut(raw_shortcut)
        chord_str = chord.to_playwright_string()
        await ctx.driver.press(chord_str, selector=spec.selector)
        return ActionResult.success(
            spec,
            data={**chord.to_dict(), "selector": spec.selector},
        )


def make_keyboard_handlers() -> dict[ActionKind, Any]:
    """Return mapping of keyboard :class:`ActionKind` values to handlers."""
    return {
        ActionKind.TYPE: TypeTextHandler(),
        ActionKind.PRESS: KeyPressHandler(),
        ActionKind.SHORTCUT: ShortcutHandler(),
    }
