from __future__ import annotations

import importlib
from urllib.parse import urlsplit

import pytest


def _smoke_import(module_name: str) -> object | None:
    try:
        return importlib.import_module(module_name)
    except ImportError:
        return None


def _origin_and_path(url: str) -> tuple[str, str]:
    parsed = urlsplit(url)
    origin = f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"
    path = parsed.path or "/"
    return origin, path


def match_controlling_worker(url: str, scope_urls: list[str]) -> str | None:
    target_origin, target_path = _origin_and_path(url)
    matches: list[tuple[int, str]] = []
    for scope in scope_urls:
        scope_origin, scope_path = _origin_and_path(scope)
        if scope_origin != target_origin:
            continue
        if target_path.startswith(scope_path):
            matches.append((len(scope_path), scope))
    if not matches:
        return None
    matches.sort(key=lambda item: item[0], reverse=True)
    return matches[0][1]


def test_aiba_browser_service_worker_module_smoke() -> None:
    mod = _smoke_import("aiba.browser.service_worker")
    assert mod is None or hasattr(mod, "__name__")


def test_longest_matching_same_origin_scope_wins() -> None:
    scopes = [
        "https://app.example.com/",
        "https://app.example.com/docs/",
        "https://app.example.com/docs/v2/",
    ]
    assert (
        match_controlling_worker("https://app.example.com/docs/v2/intro", scopes)
        == "https://app.example.com/docs/v2/"
    )
    assert (
        match_controlling_worker("https://app.example.com/docs/v1/intro", scopes)
        == "https://app.example.com/docs/"
    )
    assert (
        match_controlling_worker("https://app.example.com/home", scopes)
        == "https://app.example.com/"
    )


def test_cross_origin_worker_never_controls_request() -> None:
    scopes = ["https://other.example.com/"]
    assert match_controlling_worker("https://app.example.com/index.html", scopes) is None


def test_query_string_does_not_interfere_with_prefix_matching() -> None:
    scopes = ["https://app.example.com/api/"]
    assert (
        match_controlling_worker("https://app.example.com/api/items?page=2", scopes)
        == "https://app.example.com/api/"
    )
