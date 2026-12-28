"""Pluggable credential vault reference parser and resolver."""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
import re
from typing import Any, Mapping, Protocol

_SECRET_URI_RE = re.compile(
    r"vault://(?P<provider>[a-zA-Z0-9_-]+)/(?P<path>[^#\s\"']+)(?:#(?P<field>[a-zA-Z0-9_.-]+))?"
)


class SecretResolutionError(LookupError):
    """Raised when a ``vault://`` credential reference cannot be resolved."""


@dataclass(frozen=True, slots=True)
class SecretReference:
    """Parsed credential pointer of the form ``vault://provider/path#field``."""

    provider: str
    path: str
    field: str | None = None

    @property
    def uri(self) -> str:
        """Reconstruct the canonical ``vault://`` URI string."""
        suffix = f"#{self.field}" if self.field else ""
        return f"vault://{self.provider}/{self.path}{suffix}"

    @classmethod
    def parse(cls, uri: str) -> SecretReference:
        """Parse a single canonical ``vault://`` reference string."""
        match = _SECRET_URI_RE.fullmatch(uri.strip())
        if match is None:
            raise ValueError(f"Invalid secret reference URI: {uri!r}")
        return cls(
            provider=match.group("provider"),
            path=match.group("path"),
            field=match.group("field"),
        )


class SecretValue:
    """Wrapper preventing accidental plaintext secret leakage in logs/reprs."""

    __slots__ = ("_value",)

    def __init__(self, value: str) -> None:
        self._value = value

    def reveal(self) -> str:
        """Return the underlying plaintext secret value."""
        return self._value

    def __repr__(self) -> str:
        return "SecretValue('***')"

    def __str__(self) -> str:
        return "***"


class SecretProvider(Protocol):
    """Backend protocol fetching raw secrets for a specific URI provider scheme."""

    def fetch(self, ref: SecretReference) -> str:
        """Resolve ``ref`` to its plaintext value or raise :class:`SecretResolutionError`."""


class EnvSecretProvider:
    """Resolves ``vault://env/<VAR>#<json_field>`` from process environment variables."""

    def __init__(self, environ: Mapping[str, str] | None = None, prefix: str = "") -> None:
        self._environ = os.environ if environ is None else environ
        self._prefix = prefix

    def fetch(self, ref: SecretReference) -> str:
        key = f"{self._prefix}{ref.path}"
        if key not in self._environ:
            raise SecretResolutionError(f"Environment secret not found: {key}")
        raw = self._environ[key]
        if ref.field is None:
            return raw
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise SecretResolutionError(
                f"Environment secret '{key}' is not valid JSON for field '{ref.field}'"
            ) from exc
        if not isinstance(parsed, dict) or ref.field not in parsed:
            raise SecretResolutionError(f"Field '{ref.field}' missing in secret '{key}'")
        return str(parsed[ref.field])


class MappingSecretProvider:
    """In-memory vault provider suitable for local workflows and unit tests."""

    def __init__(self, entries: Mapping[str, str | Mapping[str, Any]]) -> None:
        self._entries = dict(entries)

    def fetch(self, ref: SecretReference) -> str:
        if ref.path not in self._entries:
            raise SecretResolutionError(f"Secret path not found: {ref.path}")
        entry = self._entries[ref.path]
        if ref.field is None:
            if isinstance(entry, Mapping):
                return json.dumps(entry)
            return str(entry)
        if not isinstance(entry, Mapping) or ref.field not in entry:
            raise SecretResolutionError(f"Field '{ref.field}' missing in secret '{ref.path}'")
        return str(entry[ref.field])


class SecretResolver:
    """Resolves ``vault://`` URIs across registered providers with optional caching."""

    def __init__(
        self,
        providers: Mapping[str, SecretProvider] | None = None,
        *,
        cache_enabled: bool = True,
    ) -> None:
        self._providers: dict[str, SecretProvider] = dict(providers) if providers else {}
        self._cache_enabled = cache_enabled
        self._cache: dict[str, str] = {}

    def register_provider(self, name: str, provider: SecretProvider) -> None:
        """Register or replace a provider backend under ``name``."""
        self._providers[name] = provider

    def clear_cache(self) -> None:
        """Evict all cached plaintext secret values."""
        self._cache.clear()

    def resolve_ref(self, ref: SecretReference) -> SecretValue:
        """Resolve a parsed :class:`SecretReference` to a wrapped :class:`SecretValue`."""
        uri = ref.uri
        if self._cache_enabled and uri in self._cache:
            return SecretValue(self._cache[uri])
        provider = self._providers.get(ref.provider)
        if provider is None:
            raise SecretResolutionError(f"Unknown secret provider: {ref.provider}")
        value = provider.fetch(ref)
        if self._cache_enabled:
            self._cache[uri] = value
        return SecretValue(value)

    def resolve_uri(self, uri: str) -> SecretValue:
        """Parse and resolve a single ``vault://`` URI."""
        return self.resolve_ref(SecretReference.parse(uri))

    def resolve_string(self, text: str) -> str:
        """Replace every embedded ``vault://`` reference inside ``text``."""

        def _replace(match: re.Match[str]) -> str:
            ref = SecretReference(
                provider=match.group("provider"),
                path=match.group("path"),
                field=match.group("field"),
            )
            return self.resolve_ref(ref).reveal()

        return _SECRET_URI_RE.sub(_replace, text)

    def resolve_mapping(self, data: Any) -> Any:
        """Recursively resolve ``vault://`` references in nested dicts, lists, and strings."""
        if isinstance(data, str):
            return self.resolve_string(data)
        if isinstance(data, dict):
            return {k: self.resolve_mapping(v) for k, v in data.items()}
        if isinstance(data, list):
            return [self.resolve_mapping(item) for item in data]
        if isinstance(data, tuple):
            return tuple(self.resolve_mapping(item) for item in data)
        return data

    def find_references(self, text: str) -> list[SecretReference]:
        """Extract all ``vault://`` references embedded within ``text``."""
        return [
            SecretReference(
                provider=m.group("provider"),
                path=m.group("path"),
                field=m.group("field"),
            )
            for m in _SECRET_URI_RE.finditer(text)
        ]
