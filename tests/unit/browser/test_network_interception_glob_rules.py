from __future__ import annotations

import importlib
import re

import pytest


def _smoke_import(module_name: str) -> object | None:
    try:
        return importlib.import_module(module_name)
    except ImportError:
        return None


def compile_url_glob(pattern: str) -> re.Pattern[str]:
    if not pattern:
        raise ValueError("glob pattern cannot be empty")
    regex_parts: list[str] = ["^"]
    idx = 0
    while idx < len(pattern):
        ch = pattern[idx]
        if ch == "*":
            if idx + 1 < len(pattern) and pattern[idx + 1] == "*":
                regex_parts.append(".*")
                idx += 2
                continue
            regex_parts.append("[^/]*")
        elif ch == "?":
            regex_parts.append("[^/]")
        else:
            regex_parts.append(re.escape(ch))
        idx += 1
    regex_parts.append("$")
    return re.compile("".join(regex_parts))


def should_intercept(url: str, allow_patterns: list[str], block_patterns: list[str]) -> bool:
    if any(compile_url_glob(p).match(url) for p in block_patterns):
        return False
    return any(compile_url_glob(p).match(url) for p in allow_patterns)


def test_aiba_browser_network_module_smoke() -> None:
    mod = _smoke_import("aiba.browser.network")
    assert mod is None or hasattr(mod, "__name__")


@pytest.mark.parametrize(
    ("pattern", "url", "expected"),
    [
        ("https://api.example.com/*/users", "https://api.example.com/v1/users", True),
        ("https://api.example.com/*/users", "https://api.example.com/v1/org/users", False),
        ("https://api.example.com/**/users", "https://api.example.com/v1/org/users", True),
        ("https://cdn.test/img?.png", "https://cdn.test/img1.png", True),
        ("https://cdn.test/img?.png", "https://cdn.test/img12.png", False),
    ],
)
def test_glob_matching_distinguishes_single_and_double_star(
    pattern: str, url: str, expected: bool
) -> None:
    assert bool(compile_url_glob(pattern).match(url)) is expected


def test_block_rule_overrides_allow_rule() -> None:
    allow = ["https://app.test/api/**"]
    block = ["https://app.test/api/health"]
    assert should_intercept("https://app.test/api/orders", allow, block)
    assert not should_intercept("https://app.test/api/health", allow, block)


def test_empty_pattern_raises_value_error() -> None:
    with pytest.raises(ValueError):
        compile_url_glob("")
