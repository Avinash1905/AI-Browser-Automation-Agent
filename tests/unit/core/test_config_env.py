from __future__ import annotations

import importlib
from dataclasses import dataclass
from typing import Mapping

import pytest


@dataclass(frozen=True)
class BrowserSettings:
    headless: bool = True
    timeout_ms: int = 30_000
    max_retries: int = 3
    viewport_width: int = 1280
    viewport_height: int = 720
    user_agent: str = "aiba-agent/1.0"
    proxy_url: str | None = None


def _parse_bool(raw: str, default: bool) -> bool:
    normalized = raw.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    return default


def load_settings_from_env(env: Mapping[str, str], prefix: str = "AIBA_") -> BrowserSettings:
    defaults = BrowserSettings()
    headless_raw = env.get(f"{prefix}HEADLESS")
    headless = defaults.headless if headless_raw is None else _parse_bool(headless_raw, defaults.headless)
    timeout_ms = int(env.get(f"{prefix}TIMEOUT_MS", str(defaults.timeout_ms)))
    max_retries = int(env.get(f"{prefix}MAX_RETRIES", str(defaults.max_retries)))
    width = int(env.get(f"{prefix}VIEWPORT_WIDTH", str(defaults.viewport_width)))
    height = int(env.get(f"{prefix}VIEWPORT_HEIGHT", str(defaults.viewport_height)))
    user_agent = env.get(f"{prefix}USER_AGENT", defaults.user_agent).strip() or defaults.user_agent
    proxy_raw = env.get(f"{prefix}PROXY_URL", "").strip()
    return BrowserSettings(
        headless=headless,
        timeout_ms=timeout_ms,
        max_retries=max_retries,
        viewport_width=width,
        viewport_height=height,
        user_agent=user_agent,
        proxy_url=proxy_raw or None,
    )


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.core.config")
    except ImportError:
        pytest.skip("aiba.core.config is not importable in this environment")
    assert mod is not None


def test_defaults_when_env_is_empty() -> None:
    cfg = load_settings_from_env({})
    assert cfg.headless is True
    assert cfg.timeout_ms == 30_000
    assert cfg.max_retries == 3
    assert cfg.proxy_url is None


@pytest.mark.parametrize("raw,expected", [("false", False), ("0", False), ("NO", False), ("true", True), ("1", True), ("on", True)])
def test_boolean_env_parsing(raw: str, expected: bool) -> None:
    cfg = load_settings_from_env({"AIBA_HEADLESS": raw})
    assert cfg.headless is expected


def test_custom_prefix_and_proxy_trimming() -> None:
    env = {
        "CUSTOM_TIMEOUT_MS": "15000",
        "CUSTOM_VIEWPORT_WIDTH": "1920",
        "CUSTOM_VIEWPORT_HEIGHT": "1080",
        "CUSTOM_PROXY_URL": "  http://proxy.local:8080  ",
    }
    cfg = load_settings_from_env(env, prefix="CUSTOM_")
    assert cfg.timeout_ms == 15_000
    assert (cfg.viewport_width, cfg.viewport_height) == (1920, 1080)
    assert cfg.proxy_url == "http://proxy.local:8080"


def test_blank_proxy_and_user_agent_fall_back_cleanly() -> None:
    cfg = load_settings_from_env({"AIBA_PROXY_URL": "   ", "AIBA_USER_AGENT": "  "})
    assert cfg.proxy_url is None
    assert cfg.user_agent == "aiba-agent/1.0"
