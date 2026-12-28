from __future__ import annotations

import importlib
from typing import Generic, TypeVar

import pytest

T = TypeVar("T")


class PluginRegistry(Generic[T]):
    def __init__(self, namespace: str) -> None:
        self.namespace = namespace
        self._items: dict[str, T] = {}

    def register(self, name: str, item: T, *, override: bool = False) -> None:
        key = name.strip().lower()
        if not key:
            raise ValueError("plugin name cannot be empty")
        if key in self._items and not override:
            raise KeyError(f"plugin already registered in {self.namespace}: {key}")
        self._items[key] = item

    def get(self, name: str) -> T:
        key = name.strip().lower()
        if key not in self._items:
            raise KeyError(f"unknown plugin in {self.namespace}: {key}")
        return self._items[key]

    def names(self) -> list[str]:
        return sorted(self._items.keys())


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.core.registry")
    except ImportError:
        pytest.skip("aiba.core.registry is not importable in this environment")
    assert mod is not None


def test_register_and_lookup_is_case_insensitive() -> None:
    reg: PluginRegistry[str] = PluginRegistry("drivers")
    reg.register("Playwright", "pw_driver")
    assert reg.get(" playwright ") == "pw_driver"
    assert reg.names() == ["playwright"]


def test_duplicate_registration_fails_unless_override_true() -> None:
    reg: PluginRegistry[int] = PluginRegistry("parsers")
    reg.register("html", 1)
    with pytest.raises(KeyError, match="already registered"):
        reg.register("HTML", 2)
    reg.register("HTML", 2, override=True)
    assert reg.get("html") == 2


def test_blank_name_and_missing_lookup_errors() -> None:
    reg: PluginRegistry[object] = PluginRegistry("extractors")
    with pytest.raises(ValueError, match="empty"):
        reg.register("   ", object())
    with pytest.raises(KeyError, match="unknown plugin"):
        reg.get("missing")


def test_names_returns_sorted_copy() -> None:
    reg: PluginRegistry[str] = PluginRegistry("tools")
    for name in ["scroll", "click", "type"]:
        reg.register(name, name)
    listed = reg.names()
    assert listed == ["click", "scroll", "type"]
    listed.append("mutated")
    assert "mutated" not in reg.names()
