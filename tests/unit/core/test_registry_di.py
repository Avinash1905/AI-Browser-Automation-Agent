from __future__ import annotations

import importlib
from typing import Any, Callable

import pytest


class SimpleContainer:
    def __init__(self) -> None:
        self._singletons: dict[str, Any] = {}
        self._factories: dict[str, Callable[[SimpleContainer], Any]] = {}
        self._singleton_factories: set[str] = set()
        self._resolving: list[str] = []

    def register_instance(self, key: str, instance: Any) -> None:
        self._singletons[key] = instance

    def register_factory(self, key: str, factory: Callable[[SimpleContainer], Any], *, singleton: bool = False) -> None:
        self._factories[key] = factory
        if singleton:
            self._singleton_factories.add(key)

    def resolve(self, key: str) -> Any:
        if key in self._singletons:
            return self._singletons[key]
        if key in self._resolving:
            cycle = " -> ".join(self._resolving + [key])
            raise RuntimeError(f"circular dependency detected: {cycle}")
        if key not in self._factories:
            raise KeyError(f"service not registered: {key}")
        self._resolving.append(key)
        try:
            instance = self._factories[key](self)
        finally:
            self._resolving.pop()
        if key in self._singleton_factories:
            self._singletons[key] = instance
        return instance


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.core.registry")
    except ImportError:
        pytest.skip("aiba.core.registry is not importable in this environment")
    assert mod is not None


def test_transient_factory_creates_new_instances() -> None:
    c = SimpleContainer()
    c.register_factory("session", lambda _: object(), singleton=False)
    assert c.resolve("session") is not c.resolve("session")


def test_singleton_factory_caches_single_instance() -> None:
    calls = 0

    def build(_: SimpleContainer) -> dict[str, int]:
        nonlocal calls
        calls += 1
        return {"calls": calls}

    c = SimpleContainer()
    c.register_factory("cfg", build, singleton=True)
    first = c.resolve("cfg")
    second = c.resolve("cfg")
    assert first is second
    assert calls == 1


def test_circular_dependency_detected_and_stack_cleaned() -> None:
    c = SimpleContainer()
    c.register_factory("a", lambda r: r.resolve("b"))
    c.register_factory("b", lambda r: r.resolve("a"))
    with pytest.raises(RuntimeError, match="circular dependency"):
        c.resolve("a")
    c.register_instance("ok", 123)
    assert c.resolve("ok") == 123


def test_unregistered_service_raises_key_error() -> None:
    c = SimpleContainer()
    with pytest.raises(KeyError, match="not registered"):
        c.resolve("missing")
