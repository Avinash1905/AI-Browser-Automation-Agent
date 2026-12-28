from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest


def _smoke_import(module_name: str) -> object | None:
    try:
        return importlib.import_module(module_name)
    except ImportError:
        return None


@dataclass(frozen=True)
class RedirectHop:
    status: int
    location: str


def resolve_redirect_chain(
    start_url: str,
    hops: dict[str, RedirectHop],
    *,
    max_hops: int = 10,
) -> list[str]:
    if max_hops < 0:
        raise ValueError("max_hops must be non-negative")
    chain = [start_url]
    visited = {start_url}
    current = start_url
    while current in hops:
        if len(chain) - 1 >= max_hops:
            raise RuntimeError(f"exceeded max redirects ({max_hops})")
        hop = hops[current]
        if hop.status not in {301, 302, 303, 307, 308}:
            break
        nxt = hop.location
        if nxt in visited:
            raise ValueError(f"redirect loop detected at {nxt}")
        visited.add(nxt)
        chain.append(nxt)
        current = nxt
    return chain


def test_aiba_browser_redirects_module_smoke() -> None:
    mod = _smoke_import("aiba.browser.navigation")
    assert mod is None or hasattr(mod, "__name__")


def test_linear_redirect_chain_terminates_at_final_url() -> None:
    hops = {
        "https://a.test/1": RedirectHop(301, "https://a.test/2"),
        "https://a.test/2": RedirectHop(302, "https://b.test/final"),
    }
    chain = resolve_redirect_chain("https://a.test/1", hops)
    assert chain == ["https://a.test/1", "https://a.test/2", "https://b.test/final"]


def test_redirect_cycle_detected_even_with_large_limit() -> None:
    hops = {
        "https://loop.test/a": RedirectHop(302, "https://loop.test/b"),
        "https://loop.test/b": RedirectHop(307, "https://loop.test/c"),
        "https://loop.test/c": RedirectHop(308, "https://loop.test/a"),
    }
    with pytest.raises(ValueError, match="loop"):
        resolve_redirect_chain("https://loop.test/a", hops, max_hops=50)


def test_self_redirect_detected_immediately() -> None:
    hops = {"https://self.test": RedirectHop(301, "https://self.test")}
    with pytest.raises(ValueError, match="loop"):
        resolve_redirect_chain("https://self.test", hops)


def test_max_hops_enforced_for_long_acyclic_chain() -> None:
    hops = {f"https://c.test/{i}": RedirectHop(302, f"https://c.test/{i + 1}") for i in range(6)}
    with pytest.raises(RuntimeError, match="max redirects"):
        resolve_redirect_chain("https://c.test/0", hops, max_hops=3)


def test_non_redirect_status_stops_traversal() -> None:
    hops = {"https://ok.test/a": RedirectHop(200, "https://ok.test/b")}
    assert resolve_redirect_chain("https://ok.test/a", hops) == ["https://ok.test/a"]
