"""Plugin registry and lightweight dependency-injection container."""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Generic, TypeVar

from aiba.core.exceptions import PluginError

T = TypeVar("T")


class Lifetime(str, Enum):
    """Lifecycle policy for container-managed dependencies."""

    SINGLETON = "singleton"
    TRANSIENT = "transient"


@dataclass(frozen=True, slots=True)
class PluginDescriptor(Generic[T]):
    """Metadata describing a registered plugin entry."""

    name: str
    factory: Callable[..., T]
    version: str = "0.1.0"
    description: str = ""
    tags: frozenset[str] = field(default_factory=frozenset)
    priority: int = 100


class PluginRegistry(Generic[T]):
    """Thread-safe named registry supporting priorities, tags, and instantiation."""

    def __init__(self, namespace: str) -> None:
        self.namespace = namespace
        self._lock = threading.RLock()
        self._entries: dict[str, PluginDescriptor[T]] = {}

    def register(
        self,
        name: str,
        factory: Callable[..., T],
        *,
        version: str = "0.1.0",
        description: str = "",
        tags: set[str] | frozenset[str] | tuple[str, ...] = (),
        priority: int = 100,
        override: bool = False,
    ) -> PluginDescriptor[T]:
        """Register a plugin factory under ``name``."""
        key = name.strip().lower()
        if not key:
            raise PluginError(
                "Plugin name must be non-empty.",
                context={"namespace": self.namespace},
            )
        descriptor = PluginDescriptor(
            name=key,
            factory=factory,
            version=version,
            description=description,
            tags=frozenset(tag.strip().lower() for tag in tags if tag.strip()),
            priority=priority,
        )
        with self._lock:
            if key in self._entries and not override:
                raise PluginError(
                    f"Plugin {key!r} is already registered in {self.namespace!r}.",
                    context={"namespace": self.namespace, "plugin": key},
                )
            self._entries[key] = descriptor
        return descriptor

    def decorator(
        self,
        name: str,
        *,
        version: str = "0.1.0",
        description: str = "",
        tags: set[str] | frozenset[str] | tuple[str, ...] = (),
        priority: int = 100,
        override: bool = False,
    ) -> Callable[[Callable[..., T]], Callable[..., T]]:
        """Decorator helper to register a class or callable factory."""

        def _wrap(obj: Callable[..., T]) -> Callable[..., T]:
            self.register(
                name,
                obj,
                version=version,
                description=description,
                tags=tags,
                priority=priority,
                override=override,
            )
            return obj

        return _wrap

    def unregister(self, name: str) -> bool:
        """Remove a plugin by name, returning whether it existed."""
        key = name.strip().lower()
        with self._lock:
            return self._entries.pop(key, None) is not None

    def get(self, name: str) -> PluginDescriptor[T]:
        """Fetch a descriptor by name or raise ``PluginError``."""
        key = name.strip().lower()
        with self._lock:
            descriptor = self._entries.get(key)
        if descriptor is None:
            raise PluginError(
                f"Plugin {key!r} not found in {self.namespace!r}.",
                context={"namespace": self.namespace, "plugin": key},
            )
        return descriptor

    def has(self, name: str) -> bool:
        key = name.strip().lower()
        with self._lock:
            return key in self._entries

    def create(self, name: str, *args: Any, **kwargs: Any) -> T:
        """Instantiate the named plugin by invoking its registered factory."""
        descriptor = self.get(name)
        try:
            return descriptor.factory(*args, **kwargs)
        except PluginError:
            raise
        except Exception as exc:
            raise PluginError(
                f"Failed to instantiate plugin {descriptor.name!r}.",
                context={"namespace": self.namespace, "plugin": descriptor.name},
                cause=exc,
            ) from exc

    def list_plugins(self, *, tag: str | None = None) -> list[PluginDescriptor[T]]:
        """Return registered plugins ordered by priority then name."""
        normalized_tag = tag.strip().lower() if tag else None
        with self._lock:
            items = list(self._entries.values())
        if normalized_tag is not None:
            items = [item for item in items if normalized_tag in item.tags]
        items.sort(key=lambda item: (item.priority, item.name))
        return items

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)

    def __contains__(self, name: object) -> bool:
        return isinstance(name, str) and self.has(name)


@dataclass(slots=True)
class _Binding:
    factory: Callable[[Container], Any]
    lifetime: Lifetime
    instance: Any = None
    initialized: bool = False


class Container:
    """Minimal typed dependency-injection container with circular-dependency checks."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._bindings: dict[Any, _Binding] = {}
        self._resolving: set[Any] = set()

    def register_instance(self, token: type[T], instance: T) -> None:
        """Bind a pre-constructed singleton instance to ``token``."""
        with self._lock:
            self._bindings[token] = _Binding(
                factory=lambda _: instance,
                lifetime=Lifetime.SINGLETON,
                instance=instance,
                initialized=True,
            )

    def register_factory(
        self,
        token: type[T],
        factory: Callable[[Container], T],
        *,
        lifetime: Lifetime = Lifetime.SINGLETON,
    ) -> None:
        """Bind a factory callable producing ``token`` instances."""
        with self._lock:
            self._bindings[token] = _Binding(factory=factory, lifetime=lifetime)

    def is_registered(self, token: type[Any]) -> bool:
        with self._lock:
            return token in self._bindings

    def resolve(self, token: type[T]) -> T:
        """Resolve and return an instance bound to ``token``."""
        with self._lock:
            binding = self._bindings.get(token)
            if binding is None:
                raise PluginError(
                    f"No binding registered for {getattr(token, '__name__', token)!r}.",
                    context={"token": str(token)},
                )
            if binding.lifetime is Lifetime.SINGLETON and binding.initialized:
                return binding.instance  # type: ignore[no-any-return]
            if token in self._resolving:
                raise PluginError(
                    f"Circular dependency detected while resolving {token!r}.",
                    context={"token": str(token)},
                )
            self._resolving.add(token)
            try:
                created = binding.factory(self)
            finally:
                self._resolving.discard(token)
            if binding.lifetime is Lifetime.SINGLETON:
                binding.instance = created
                binding.initialized = True
            return created  # type: ignore[no-any-return]

    def clear(self) -> None:
        with self._lock:
            self._bindings.clear()
            self._resolving.clear()

    def child(self) -> Container:
        """Create a child container inheriting current singleton instances."""
        sub = Container()
        with self._lock:
            for token, binding in self._bindings.items():
                sub._bindings[token] = _Binding(
                    factory=binding.factory,
                    lifetime=binding.lifetime,
                    instance=binding.instance,
                    initialized=binding.initialized,
                )
        return sub
