"""Tests for browser driver sessions, tab pool lifecycle, and viewport profiles."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from aiba.browser.base import (
    BrowserConfig,
    BrowserError,
    BrowserSession,
    ElementInfo,
    NavigationOptions,
    PageSnapshot,
    ScreenshotOptions,
    SessionState,
    SessionStateError,
)
from aiba.browser.tab_pool import TabPool, TabPoolExhaustedError, TabState
from aiba.browser.viewports import DeviceCategory, DeviceProfileRegistry, Orientation


class _FakeDriver:
    def __init__(self) -> None:
        self.started = False
        self.url = "about:blank"

    async def start(self, config: BrowserConfig) -> None:
        self.started = True

    async def stop(self) -> None:
        self.started = False

    async def navigate(self, url: str, options: NavigationOptions | None = None) -> PageSnapshot:
        self.url = url
        return PageSnapshot(url=url, title="Fake", html="<h1>Fake</h1>")

    async def current_url(self) -> str:
        return self.url

    async def title(self) -> str:
        return "Fake"

    async def content(self) -> str:
        return "<h1>Fake</h1>"

    async def snapshot(self) -> PageSnapshot:
        return PageSnapshot(url=self.url, title="Fake", html="<h1>Fake</h1>")

    async def query_selector(self, selector: str) -> ElementInfo | None:
        return ElementInfo(selector=selector, tag="button", text="OK")

    async def query_selector_all(self, selector: str) -> list[ElementInfo]:
        return [ElementInfo(selector=selector, tag="button", text="OK")]

    async def click(self, selector: str, *, timeout_ms: int | None = None) -> None:
        return None

    async def fill(self, selector: str, value: str, *, timeout_ms: int | None = None) -> None:
        return None

    async def press(self, key: str, *, selector: str | None = None) -> None:
        return None

    async def evaluate(self, script: str, arg: Any = None) -> Any:
        return arg

    async def screenshot(self, options: ScreenshotOptions | None = None) -> bytes:
        return b"PNG"


def test_browser_config_and_screenshot_validation() -> None:
    BrowserConfig().validate()
    with pytest.raises(ValueError, match="Viewport"):
        BrowserConfig(viewport_width=-1).validate()
    with pytest.raises(ValueError, match="JPEG"):
        ScreenshotOptions(image_format="png", quality=80).validate()
    ScreenshotOptions(image_format="jpeg", quality=80).validate()


def test_browser_session_lifecycle() -> None:
    async def _run() -> None:
        session = BrowserSession(_FakeDriver())
        assert session.state is SessionState.CREATED
        async with session:
            assert session.is_ready is True
            snap = await session.driver.navigate("https://example.com")
            assert snap.url == "https://example.com"
        assert session.state is SessionState.CLOSED
        with pytest.raises(SessionStateError):
            session.require_state(SessionState.READY)

    asyncio.run(_run())


def test_tab_pool_lru_eviction_and_pinning() -> None:
    now = [100.0]
    pool = TabPool(max_tabs=2, idle_ttl_seconds=60.0, clock=lambda: now[0])
    t1 = pool.open_tab("https://one.example", pinned=True, activate=False)
    t2 = pool.open_tab("https://two.example", activate=True)
    assert t1.state is TabState.PINNED
    assert t2.state is TabState.ACTIVE
    with pytest.raises(BrowserError):
        pool.close_tab(t1.tab_id)
    with pytest.raises(TabPoolExhaustedError):
        pool.open_tab("https://three.example")

    pool.release(t2.tab_id)
    now[0] += 10.0
    t3 = pool.open_tab("https://three.example", activate=True)
    assert t3.tab_id in {t.tab_id for t in pool.find_by_url("three.example")}
    assert pool.close_all() == 2


def test_device_profile_registry_and_rotation() -> None:
    registry = DeviceProfileRegistry()
    mobile = registry.get("mobile_iphone_15")
    assert mobile.category is DeviceCategory.MOBILE
    assert mobile.orientation is Orientation.PORTRAIT
    rotated = mobile.rotated()
    assert rotated.orientation is Orientation.LANDSCAPE
    assert len(registry.responsive_matrix()) == 3
    closest = registry.find_closest(1280, 720)
    assert closest.name == "desktop_hd"
    assert closest.to_cdp_metrics()["width"] == 1280
