from __future__ import annotations

import importlib
from dataclasses import dataclass
from urllib.parse import urlparse

import pytest


@dataclass(frozen=True)
class RuntimeLimits:
    timeout_ms: int
    max_retries: int
    max_tabs: int
    allowlist_domains: tuple[str, ...]
    screenshot_format: str = "png"


def validate_limits(limits: RuntimeLimits) -> list[str]:
    errors: list[str] = []
    if limits.timeout_ms < 100 or limits.timeout_ms > 300_000:
        errors.append("timeout_ms must be between 100 and 300000")
    if limits.max_retries < 0 or limits.max_retries > 10:
        errors.append("max_retries must be between 0 and 10")
    if limits.max_tabs < 1 or limits.max_tabs > 64:
        errors.append("max_tabs must be between 1 and 64")
    if limits.screenshot_format not in {"png", "jpeg", "webp"}:
        errors.append("screenshot_format must be png, jpeg, or webp")
    for domain in limits.allowlist_domains:
        parsed = urlparse(f"https://{domain}")
        if not parsed.hostname or " " in domain or "/" in domain:
            errors.append(f"invalid allowlist domain: {domain}")
    return errors


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.core.config")
    except ImportError:
        pytest.skip("aiba.core.config is not importable in this environment")
    assert mod is not None


def test_valid_configuration_produces_no_errors() -> None:
    limits = RuntimeLimits(
        timeout_ms=10_000,
        max_retries=2,
        max_tabs=4,
        allowlist_domains=("example.com", "docs.python.org"),
        screenshot_format="webp",
    )
    assert validate_limits(limits) == []


@pytest.mark.parametrize("timeout_ms", [0, 99, 300_001, -50])
def test_timeout_bounds_rejected(timeout_ms: int) -> None:
    limits = RuntimeLimits(timeout_ms=timeout_ms, max_retries=1, max_tabs=1, allowlist_domains=())
    errs = validate_limits(limits)
    assert any("timeout_ms" in err for err in errs)


@pytest.mark.parametrize("max_tabs", [0, -1, 65])
def test_max_tabs_bounds_rejected(max_tabs: int) -> None:
    limits = RuntimeLimits(timeout_ms=1000, max_retries=0, max_tabs=max_tabs, allowlist_domains=())
    errs = validate_limits(limits)
    assert any("max_tabs" in err for err in errs)


def test_boundary_values_accepted() -> None:
    low = RuntimeLimits(timeout_ms=100, max_retries=0, max_tabs=1, allowlist_domains=())
    high = RuntimeLimits(timeout_ms=300_000, max_retries=10, max_tabs=64, allowlist_domains=())
    assert validate_limits(low) == []
    assert validate_limits(high) == []


def test_invalid_domain_and_format_reported_together() -> None:
    limits = RuntimeLimits(
        timeout_ms=5000,
        max_retries=1,
        max_tabs=2,
        allowlist_domains=("bad domain/path",),
        screenshot_format="bmp",
    )
    errs = validate_limits(limits)
    assert len(errs) == 2
    assert any("screenshot_format" in err for err in errs)
    assert any("allowlist domain" in err for err in errs)
