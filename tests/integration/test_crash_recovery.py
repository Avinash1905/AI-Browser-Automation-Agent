from __future__ import annotations

import importlib
from dataclasses import dataclass, field

import pytest


@dataclass
class PageState:
    url: str
    cookies: dict[str, str] = field(default_factory=dict)
    alive: bool = True


class CrashRecoveryManager:
    def __init__(self, max_restarts: int = 2) -> None:
        self.max_restarts = max_restarts
        self.restarts = 0

    def recover(self, snapshot: PageState) -> PageState:
        if snapshot.alive:
            return snapshot
        if self.restarts >= self.max_restarts:
            raise RuntimeError("crash recovery circuit breaker tripped")
        self.restarts += 1
        return PageState(url=snapshot.url, cookies=dict(snapshot.cookies), alive=True)


def test_aiba_recovery_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.runtime.recovery")
    except ImportError:
        pytest.skip("aiba.runtime.recovery is not installed in this environment")
    assert mod is not None


def test_healthy_page_does_not_consume_restart_budget() -> None:
    mgr = CrashRecoveryManager(max_restarts=1)
    page = PageState("https://app.test", {"sid": "1"}, alive=True)
    assert mgr.recover(page) is page
    assert mgr.restarts == 0


def test_crashed_page_respawns_with_restored_url_and_cookies() -> None:
    mgr = CrashRecoveryManager(max_restarts=2)
    crashed = PageState("https://app.test/checkout", {"sid": "xyz"}, alive=False)
    restored = mgr.recover(crashed)
    assert restored.alive is True
    assert restored.url == crashed.url
    assert restored.cookies == {"sid": "xyz"}
    assert restored.cookies is not crashed.cookies
    assert mgr.restarts == 1


def test_circuit_breaker_trips_after_max_restarts() -> None:
    mgr = CrashRecoveryManager(max_restarts=2)
    crashed = PageState("https://app.test", alive=False)
    mgr.recover(crashed)
    mgr.recover(crashed)
    with pytest.raises(RuntimeError, match="circuit breaker"):
        mgr.recover(crashed)
