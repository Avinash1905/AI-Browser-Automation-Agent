"""Sandboxed in-memory mock browser driver for deterministic testing."""

from __future__ import annotations

import copy
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from aiba.browser.base import (
    BrowserConfig,
    BrowserError,
    ElementInfo,
    ElementNotFoundError,
    NavigationError,
    NavigationOptions,
    PageSnapshot,
    ScreenshotOptions,
)

_FAKE_PNG_HEADER = b"\x89PNG\r\n\x1a\nMOCK"
_FAKE_JPEG_HEADER = b"\xff\xd8\xff\xe0MOCK"


@dataclass(slots=True)
class MockPage:
    """In-memory page fixture registered with :class:`MockBrowserDriver`."""

    url: str
    title: str = "Mock Page"
    html: str = "<html><body></body></html>"
    status_code: int = 200
    headers: dict[str, str] = field(default_factory=lambda: {"content-type": "text/html"})
    elements: list[ElementInfo] = field(default_factory=list)


@dataclass(slots=True)
class RecordedEvent:
    """Captures an operation executed on :class:`MockBrowserDriver`."""

    kind: str
    payload: dict[str, Any] = field(default_factory=dict)


class MockBrowserDriver:
    """Pure-memory implementation of the :class:`BrowserDriver` protocol."""

    def __init__(self, pages: dict[str, MockPage] | None = None, *, strict_routes: bool = False) -> None:
        self._routes: dict[str, MockPage] = {url: copy.deepcopy(page) for url, page in (pages or {}).items()}
        self._strict_routes = strict_routes
        self._started = False
        self._config: BrowserConfig | None = None
        self._current_page = MockPage(url="about:blank", title="Blank", html="<html></html>")
        self._history: list[str] = []
        self._events: list[RecordedEvent] = []
        self._script_handlers: dict[str, Callable[[Any], Any]] = {}
        self._click_handlers: dict[str, Callable[[], None]] = {}
        self._values: dict[str, str] = {}

    def _require_started(self) -> None:
        if not self._started:
            raise BrowserError("MockBrowserDriver is not started.", code="DRIVER_NOT_STARTED")

    def register_page(self, page: MockPage) -> None:
        self._routes[page.url] = copy.deepcopy(page)

    def register_script(self, script: str, handler: Callable[[Any], Any]) -> None:
        self._script_handlers[script] = handler

    def on_click(self, selector: str, handler: Callable[[], None]) -> None:
        self._click_handlers[selector] = handler

    def add_element(self, element: ElementInfo) -> None:
        self._current_page.elements.append(copy.deepcopy(element))

    @property
    def events(self) -> list[RecordedEvent]:
        return list(self._events)

    @property
    def history(self) -> list[str]:
        return list(self._history)

    @property
    def values(self) -> dict[str, str]:
        return dict(self._values)

    async def start(self, config: BrowserConfig) -> None:
        config.validate()
        self._config = config
        self._started = True
        self._events.append(RecordedEvent("start", {"browser_type": config.browser_type, "headless": config.headless}))

    async def stop(self) -> None:
        self._started = False
        self._events.append(RecordedEvent("stop"))

    async def navigate(self, url: str, options: NavigationOptions | None = None) -> PageSnapshot:
        self._require_started()
        if url in self._routes:
            self._current_page = copy.deepcopy(self._routes[url])
        elif self._strict_routes:
            raise NavigationError(f"No mock route registered for {url}", url=url)
        else:
            self._current_page = MockPage(url=url, title=f"Page: {url}", html=f"<html><body>{url}</body></html>")
        self._history.append(url)
        self._events.append(
            RecordedEvent(
                "navigate",
                {"url": url, "wait_until": options.wait_until if options else "load"},
            )
        )
        return await self.snapshot()

    async def current_url(self) -> str:
        self._require_started()
        return self._current_page.url

    async def title(self) -> str:
        self._require_started()
        return self._current_page.title

    async def content(self) -> str:
        self._require_started()
        return self._current_page.html

    async def snapshot(self) -> PageSnapshot:
        self._require_started()
        return PageSnapshot(
            url=self._current_page.url,
            title=self._current_page.title,
            html=self._current_page.html,
            status_code=self._current_page.status_code,
            headers=dict(self._current_page.headers),
            elements=copy.deepcopy(self._current_page.elements),
            metadata={"driver": "mock", "history_len": len(self._history)},
        )

    async def query_selector(self, selector: str) -> ElementInfo | None:
        self._require_started()
        for element in self._current_page.elements:
            if element.selector == selector:
                return copy.deepcopy(element)
        return None

    async def query_selector_all(self, selector: str) -> list[ElementInfo]:
        self._require_started()
        return [copy.deepcopy(el) for el in self._current_page.elements if el.selector == selector]

    async def click(self, selector: str, *, timeout_ms: int | None = None) -> None:
        self._require_started()
        element = await self.query_selector(selector)
        if element is None:
            raise ElementNotFoundError(selector, timeout_ms=timeout_ms)
        if not element.enabled:
            raise BrowserError(f"Element '{selector}' is disabled.", code="ELEMENT_DISABLED")
        if selector in self._click_handlers:
            self._click_handlers[selector]()
        self._events.append(RecordedEvent("click", {"selector": selector}))

    async def fill(self, selector: str, value: str, *, timeout_ms: int | None = None) -> None:
        self._require_started()
        target = next((el for el in self._current_page.elements if el.selector == selector), None)
        if target is None:
            raise ElementNotFoundError(selector, timeout_ms=timeout_ms)
        if not target.enabled:
            raise BrowserError(f"Element '{selector}' is disabled.", code="ELEMENT_DISABLED")
        target.attributes["value"] = value
        self._values[selector] = value
        self._events.append(RecordedEvent("fill", {"selector": selector, "length": len(value)}))

    async def press(self, key: str, *, selector: str | None = None) -> None:
        self._require_started()
        if selector is not None and await self.query_selector(selector) is None:
            raise ElementNotFoundError(selector)
        self._events.append(RecordedEvent("press", {"key": key, "selector": selector}))

    async def evaluate(self, script: str, arg: Any = None) -> Any:
        self._require_started()
        self._events.append(RecordedEvent("evaluate", {"script": script}))
        if script in self._script_handlers:
            return self._script_handlers[script](arg)
        if script == "() => window.location.href":
            return self._current_page.url
        if script == "() => document.title":
            return self._current_page.title
        return None

    async def screenshot(self, options: ScreenshotOptions | None = None) -> bytes:
        self._require_started()
        opts = options or ScreenshotOptions()
        opts.validate()
        if opts.selector is not None and await self.query_selector(opts.selector) is None:
            raise ElementNotFoundError(opts.selector)
        self._events.append(
            RecordedEvent(
                "screenshot",
                {"full_page": opts.full_page, "format": opts.image_format, "selector": opts.selector},
            )
        )
        prefix = _FAKE_PNG_HEADER if opts.image_format == "png" else _FAKE_JPEG_HEADER
        return prefix + self._current_page.url.encode("utf-8")
