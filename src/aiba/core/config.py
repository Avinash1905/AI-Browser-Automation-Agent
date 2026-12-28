"""Typed settings and environment configuration loader for ``aiba``."""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

ENV_PREFIX = "AIBA_"
VALID_ENVIRONMENTS = frozenset({"development", "staging", "production", "test"})
VALID_LOG_LEVELS = frozenset({"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"})


def _parse_bool(value: str | bool, name: str) -> bool:
    if isinstance(value, bool):
        return value
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"Invalid boolean for {name}: {value!r}")


def _parse_int(value: str | int, name: str) -> int:
    if isinstance(value, bool):
        raise ValueError(f"Invalid integer for {name}: {value!r}")
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid integer for {name}: {value!r}") from exc


def _parse_float(value: str | float, name: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"Invalid float for {name}: {value!r}")
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid float for {name}: {value!r}") from exc


def _parse_csv(value: str | list[str] | tuple[str, ...]) -> tuple[str, ...]:
    if isinstance(value, str):
        return tuple(item.strip() for item in value.split(",") if item.strip())
    return tuple(str(item).strip() for item in value if str(item).strip())


@dataclass(frozen=True, slots=True)
class BrowserSettings:
    """Browser runtime configuration."""

    headless: bool = True
    viewport_width: int = 1280
    viewport_height: int = 720
    default_timeout_ms: int = 15_000
    navigation_timeout_ms: int = 30_000
    user_agent: str = "AIBA/0.1.0"
    allowed_schemes: tuple[str, ...] = ("http", "https")

    def validate(self) -> None:
        if self.viewport_width <= 0 or self.viewport_height <= 0:
            raise ValueError("Viewport dimensions must be positive integers.")
        if self.default_timeout_ms <= 0 or self.navigation_timeout_ms <= 0:
            raise ValueError("Browser timeouts must be positive.")
        if not self.allowed_schemes:
            raise ValueError("At least one URL scheme must be allowed.")


@dataclass(frozen=True, slots=True)
class AgentSettings:
    """Automation agent execution controls."""

    max_steps: int = 50
    max_retries: int = 3
    retry_backoff_seconds: float = 0.5
    action_delay_ms: int = 100
    self_heal_threshold: float = 0.65

    def validate(self) -> None:
        if self.max_steps <= 0:
            raise ValueError("max_steps must be positive.")
        if self.max_retries < 0:
            raise ValueError("max_retries cannot be negative.")
        if self.retry_backoff_seconds < 0:
            raise ValueError("retry_backoff_seconds cannot be negative.")
        if not 0.0 <= self.self_heal_threshold <= 1.0:
            raise ValueError("self_heal_threshold must be between 0.0 and 1.0.")


@dataclass(frozen=True, slots=True)
class DomSettings:
    """DOM parsing, pruning, and serialization settings."""

    max_tree_depth: int = 64
    max_text_length: int = 500
    token_budget: int = 4096
    include_hidden: bool = False
    track_iframes: bool = True
    track_shadow_dom: bool = True

    def validate(self) -> None:
        if self.max_tree_depth <= 0:
            raise ValueError("max_tree_depth must be positive.")
        if self.max_text_length <= 0:
            raise ValueError("max_text_length must be positive.")
        if self.token_budget < 64:
            raise ValueError("token_budget must be at least 64.")


@dataclass(frozen=True, slots=True)
class CacheSettings:
    """Caching defaults for parsed snapshots and selectors."""

    enabled: bool = True
    max_entries: int = 512
    default_ttl_seconds: float = 300.0

    def validate(self) -> None:
        if self.max_entries <= 0:
            raise ValueError("max_entries must be positive.")
        if self.default_ttl_seconds <= 0:
            raise ValueError("default_ttl_seconds must be positive.")


@dataclass(frozen=True, slots=True)
class TelemetrySettings:
    """Logging, metrics, and tracing configuration."""

    log_level: str = "INFO"
    json_logs: bool = False
    enable_tracing: bool = True
    service_name: str = "aiba"

    def validate(self) -> None:
        if self.log_level.upper() not in VALID_LOG_LEVELS:
            raise ValueError(f"Unsupported log level: {self.log_level!r}")
        if not self.service_name.strip():
            raise ValueError("service_name must be non-empty.")


@dataclass(frozen=True, slots=True)
class Settings:
    """Aggregate root configuration object for ``aiba``."""

    environment: str = "development"
    browser: BrowserSettings = field(default_factory=BrowserSettings)
    agent: AgentSettings = field(default_factory=AgentSettings)
    dom: DomSettings = field(default_factory=DomSettings)
    cache: CacheSettings = field(default_factory=CacheSettings)
    telemetry: TelemetrySettings = field(default_factory=TelemetrySettings)

    def validate(self) -> Settings:
        """Validate all configuration sections and return ``self``."""
        if self.environment not in VALID_ENVIRONMENTS:
            raise ValueError(f"Unsupported environment: {self.environment!r}")
        self.browser.validate()
        self.agent.validate()
        self.dom.validate()
        self.cache.validate()
        self.telemetry.validate()
        return self

    def to_dict(self) -> dict[str, Any]:
        """Serialize settings into a JSON-compatible dictionary."""
        return asdict(self)


def _merge_mapping(base: dict[str, Any], override: Mapping[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, value in override.items():
        if isinstance(value, Mapping) and isinstance(merged.get(key), dict):
            merged[key] = _merge_mapping(merged[key], value)
        else:
            merged[key] = value
    return merged


def _build_env_overrides(env: Mapping[str, str], prefix: str) -> dict[str, Any]:
    """Translate prefixed env vars into nested section overrides."""
    mapping: dict[str, tuple[str, str, Any]] = {
        "ENV": ("", "environment", str),
        "BROWSER_HEADLESS": ("browser", "headless", _parse_bool),
        "BROWSER_VIEWPORT_WIDTH": ("browser", "viewport_width", _parse_int),
        "BROWSER_VIEWPORT_HEIGHT": ("browser", "viewport_height", _parse_int),
        "BROWSER_DEFAULT_TIMEOUT_MS": ("browser", "default_timeout_ms", _parse_int),
        "BROWSER_NAVIGATION_TIMEOUT_MS": ("browser", "navigation_timeout_ms", _parse_int),
        "BROWSER_USER_AGENT": ("browser", "user_agent", str),
        "BROWSER_ALLOWED_SCHEMES": ("browser", "allowed_schemes", lambda v, _: _parse_csv(v)),
        "AGENT_MAX_STEPS": ("agent", "max_steps", _parse_int),
        "AGENT_MAX_RETRIES": ("agent", "max_retries", _parse_int),
        "AGENT_RETRY_BACKOFF_SECONDS": ("agent", "retry_backoff_seconds", _parse_float),
        "AGENT_ACTION_DELAY_MS": ("agent", "action_delay_ms", _parse_int),
        "AGENT_SELF_HEAL_THRESHOLD": ("agent", "self_heal_threshold", _parse_float),
        "DOM_MAX_TREE_DEPTH": ("dom", "max_tree_depth", _parse_int),
        "DOM_MAX_TEXT_LENGTH": ("dom", "max_text_length", _parse_int),
        "DOM_TOKEN_BUDGET": ("dom", "token_budget", _parse_int),
        "DOM_INCLUDE_HIDDEN": ("dom", "include_hidden", _parse_bool),
        "DOM_TRACK_IFRAMES": ("dom", "track_iframes", _parse_bool),
        "DOM_TRACK_SHADOW_DOM": ("dom", "track_shadow_dom", _parse_bool),
        "CACHE_ENABLED": ("cache", "enabled", _parse_bool),
        "CACHE_MAX_ENTRIES": ("cache", "max_entries", _parse_int),
        "CACHE_DEFAULT_TTL_SECONDS": ("cache", "default_ttl_seconds", _parse_float),
        "LOG_LEVEL": ("telemetry", "log_level", lambda v, _: v.upper()),
        "JSON_LOGS": ("telemetry", "json_logs", _parse_bool),
        "ENABLE_TRACING": ("telemetry", "enable_tracing", _parse_bool),
        "SERVICE_NAME": ("telemetry", "service_name", str),
    }
    overrides: dict[str, Any] = {}
    for suffix, (section, field_name, parser) in mapping.items():
        env_key = f"{prefix}{suffix}"
        if env_key not in env:
            continue
        raw = env[env_key]
        parsed = parser(raw) if parser is str else parser(raw, env_key)
        if not section:
            overrides[field_name] = parsed
        else:
            overrides.setdefault(section, {})[field_name] = parsed
    return overrides


def load_settings(
    config_path: str | Path | None = None,
    env: Mapping[str, str] | None = None,
    prefix: str = ENV_PREFIX,
) -> Settings:
    """Load, merge, and validate settings from defaults, optional JSON, and env."""
    data = Settings().to_dict()
    if config_path is not None:
        path = Path(config_path)
        raw_json = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw_json, dict):
            raise ValueError(f"Config file {path} must contain a JSON object.")
        data = _merge_mapping(data, raw_json)

    source_env = os.environ if env is None else env
    data = _merge_mapping(data, _build_env_overrides(source_env, prefix))

    browser_raw = dict(data["browser"])
    browser_raw["allowed_schemes"] = _parse_csv(browser_raw["allowed_schemes"])
    telemetry_raw = dict(data["telemetry"])
    telemetry_raw["log_level"] = str(telemetry_raw["log_level"]).upper()

    settings = Settings(
        environment=str(data["environment"]).lower(),
        browser=BrowserSettings(**browser_raw),
        agent=AgentSettings(**data["agent"]),
        dom=DomSettings(**data["dom"]),
        cache=CacheSettings(**data["cache"]),
        telemetry=TelemetrySettings(**telemetry_raw),
    )
    return settings.validate()
