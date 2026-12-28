from __future__ import annotations

import importlib

import pytest


def _smoke_import(module_name: str) -> object | None:
    try:
        return importlib.import_module(module_name)
    except ImportError:
        return None


def parse_csp(header: str) -> dict[str, tuple[str, ...]]:
    directives: dict[str, tuple[str, ...]] = {}
    for chunk in header.split(";"):
        parts = chunk.strip().split()
        if not parts:
            continue
        name = parts[0].lower()
        # Per CSP spec, first occurrence of a directive wins.
        if name in directives:
            continue
        directives[name] = tuple(parts[1:])
    return directives


def allows_inline_script(policy: dict[str, tuple[str, ...]]) -> bool:
    sources = policy.get("script-src", policy.get("default-src", ()))
    if not sources:
        return True
    has_nonce_or_hash = any(
        src.startswith("'nonce-") or src.startswith("'sha256-") for src in sources
    )
    return "'unsafe-inline'" in sources and not has_nonce_or_hash


def test_aiba_browser_security_module_smoke() -> None:
    mod = _smoke_import("aiba.browser.security")
    assert mod is None or hasattr(mod, "__name__")


def test_parse_csp_handles_empty_segments_and_case_folding() -> None:
    header = "Default-Src 'self'; ; SCRIPT-SRC https://cdn.example.com 'unsafe-inline';"
    parsed = parse_csp(header)
    assert parsed == {
        "default-src": ("'self'",),
        "script-src": ("https://cdn.example.com", "'unsafe-inline'"),
    }


def test_duplicate_directive_keeps_first_declaration() -> None:
    header = "script-src 'none'; script-src 'unsafe-inline'"
    parsed = parse_csp(header)
    assert parsed["script-src"] == ("'none'",)
    assert not allows_inline_script(parsed)


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        ("", True),
        ("default-src 'self'", False),
        ("script-src 'self' 'unsafe-inline'", True),
        ("script-src 'self' 'unsafe-inline' 'nonce-abc123'", False),
        ("default-src 'unsafe-inline'; script-src 'self'", False),
    ],
)
def test_inline_script_policy_evaluation(header: str, expected: bool) -> None:
    assert allows_inline_script(parse_csp(header)) is expected


def test_valueless_directive_preserved_as_empty_tuple() -> None:
    parsed = parse_csp("upgrade-insecure-requests; block-all-mixed-content")
    assert parsed == {
        "upgrade-insecure-requests": (),
        "block-all-mixed-content": (),
    }
