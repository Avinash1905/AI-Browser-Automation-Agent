"""Playwright adapter implementing the :class:`BrowserDriver` protocol."""

from __future__ import annotations

from dataclasses import dataclass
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

try:
    from playwright.async_api import async_playwright  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - optional dependency
    async_playwright = None  # type: ignore[assignment]


def is_playwright_available() -> bool:
    """Return ``True`` when the optional ``playwright`` package is importable."""
    return async_playwright is not None


@dataclass(slots=True)
class PlaywrightLaunchSpec:
    """Translated Playwright launch and context kwargs derived from BrowserConfig."""

    browser_type: str
    launch_kwargs: dict[str, Any]
    context_kwargs: dict[str, Any]


def build_launch_spec(config: BrowserConfig) -> PlaywrightLaunchSpec:
    """Convert :class:`BrowserConfig` into Playwright launch/context dictionaries."""
    config.validate()
    launch_kwargs: dict[str, Any] = {
        "headless": config.headless,
        "args": list(config.extra_args),
    }
    if config.proxy_url:
        launch_kwargs["proxy"] = {"server": config.proxy_url}
    if config.env:
        launch_kwargs["env"] = dict(config.env)

    context_kwargs: dict[str, Any] = {
        "viewport": {"width": config.viewport_width, "height": config.viewport_height},
        "locale": config.locale,
        "timezone_id": config.timezone_id,
        "ignore_https_errors": config.ignore_https_errors,
    }
    if config.user_agent:
        context_kwargs["user_agent"] = config.user_agent

    return PlaywrightLaunchSpec(
        browser_type=config.browser_type,
        launch_kwargs=launch_kwargs,
        context_kwargs=context_kwargs,
    )


class PlaywrightUnavailableError(BrowserError):
    """Raised when Playwright operations are invoked without Playwright installed."""

    def __init__(self) -> None:
        super().__init__(
            "Optional dependency 'playwright' is not installed. "
            "Install with: pip install playwright && playwright install",
            code="PLAYWRIGHT_UNAVAILABLE",
        )


class PlaywrightDriver:
    """Async wrapper adapting Playwright's Page/Context APIs to BrowserDriver."""

    def __init__(self, *, playwright_factory: Any = None) -> None:
        self._factory = playwright_factory
        self._config: BrowserConfig | None = None
        self._playwright: Any = None
        self._browser: Any = None
        self._context: Any = None
        self._page: Any = None

    def _require_page(self) -> Any:
        if self._page is None:
            raise BrowserError("PlaywrightDriver is not started.", code="DRIVER_NOT_STARTED")
        return self._page

    async def start(self, config: BrowserConfig) -> None:
        spec = build_launch_spec(config)
        factory = self._factory if self._factory is not None else async_playwright
        if factory is None:
            raise PlaywrightUnavailableError()

        self._config = config
        manager = factory()
        self._playwright = await manager.start() if hasattr(manager, "start") else await manager.__aenter__()
        launcher = getattr(self._playwright, spec.browser_type, None)
        if launcher is None:
            await self.stop()
            raise BrowserError(f"Unsupported Playwright browser type: {spec.browser_type}")

        self._browser = await launcher.launch(**spec.launch_kwargs)
        self._context = await self._browser.new_context(**spec.context_kwargs)
        self._context.set_default_timeout(config.default_timeout_ms)
        self._context.set_default_navigation_timeout(config.navigation_timeout_ms)
        self._page = await self._context.new_page()

    async def stop(self) -> None:
        errors: list[str] = []
        for attr in ("_page", "_context", "_browser"):
            resource = getattr(self, attr)
            setattr(self, attr, None)
            if resource is not None:
                try:
                    await resource.close()
                except Exception as exc:
                    errors.append(f"{attr}: {exc}")

        if self._playwright is not None:
            pw = self._playwright
            self._playwright = None
            try:
                if hasattr(pw, "stop"):
                    await pw.stop()
            except Exception as exc:
                errors.append(f"_playwright: {exc}")

        if errors:
            raise BrowserError("Errors while closing Playwright resources: " + "; ".join(errors))

    async def navigate(self, url: str, options: NavigationOptions | None = None) -> PageSnapshot:
        page = self._require_page()
        opts = options or NavigationOptions()
        kwargs: dict[str, Any] = {"wait_until": opts.wait_until}
        if opts.timeout_ms is not None:
            kwargs["timeout"] = opts.timeout_ms
        if opts.referer is not None:
            kwargs["referer"] = opts.referer
        try:
            response = await page.goto(url, **kwargs)
        except Exception as exc:
            raise NavigationError(f"Failed to navigate to {url}: {exc}", url=url) from exc

        status_code = response.status if response is not None else None
        headers = dict(response.headers) if response is not None and hasattr(response, "headers") else {}
        snap = await self.snapshot()
        snap.status_code = status_code
        snap.headers = headers
        return snap

    async def current_url(self) -> str:
        return str(self._require_page().url)

    async def title(self) -> str:
        return str(await self._require_page().title())

    async def content(self) -> str:
        return str(await self._require_page().content())

    async def snapshot(self) -> PageSnapshot:
        page = self._require_page()
        return PageSnapshot(
            url=str(page.url),
            title=str(await page.title()),
            html=str(await page.content()),
            metadata={"driver": "playwright"},
        )

    async def _extract_element(self, selector: str, handle: Any) -> ElementInfo:
        tag = str(await handle.evaluate("el => el.tagName.toLowerCase()"))
        text = str(await handle.inner_text()) if hasattr(handle, "inner_text") else ""
        visible = bool(await handle.is_visible()) if hasattr(handle, "is_visible") else True
        enabled = bool(await handle.is_enabled()) if hasattr(handle, "is_enabled") else True
        attrs = await handle.evaluate(
            "el => Object.fromEntries(Array.from(el.attributes).map(a => [a.name, a.value]))"
        )
        box = await handle.bounding_box() if hasattr(handle, "bounding_box") else None
        return ElementInfo(
            selector=selector,
            tag=tag,
            text=text,
            attributes=dict(attrs) if isinstance(attrs, dict) else {},
            visible=visible,
            enabled=enabled,
            bounding_box=dict(box) if isinstance(box, dict) else None,
        )

    async def query_selector(self, selector: str) -> ElementInfo | None:
        handle = await self._require_page().query_selector(selector)
        if handle is None:
            return None
        return await self._extract_element(selector, handle)

    async def query_selector_all(self, selector: str) -> list[ElementInfo]:
        handles = await self._require_page().query_selector_all(selector)
        return [await self._extract_element(selector, h) for h in handles]

    async def click(self, selector: str, *, timeout_ms: int | None = None) -> None:
        kwargs = {"timeout": timeout_ms} if timeout_ms is not None else {}
        try:
            await self._require_page().click(selector, **kwargs)
        except Exception as exc:
            raise ElementNotFoundError(selector, timeout_ms=timeout_ms) from exc

    async def fill(self, selector: str, value: str, *, timeout_ms: int | None = None) -> None:
        kwargs = {"timeout": timeout_ms} if timeout_ms is not None else {}
        try:
            await self._require_page().fill(selector, value, **kwargs)
        except Exception as exc:
            raise ElementNotFoundError(selector, timeout_ms=timeout_ms) from exc

    async def press(self, key: str, *, selector: str | None = None) -> None:
        page = self._require_page()
        if selector is not None:
            await page.press(selector, key)
        else:
            await page.keyboard.press(key)

    async def evaluate(self, script: str, arg: Any = None) -> Any:
        page = self._require_page()
        return await page.evaluate(script) if arg is None else await page.evaluate(script, arg)

    async def screenshot(self, options: ScreenshotOptions | None = None) -> bytes:
        opts = options or ScreenshotOptions()
        opts.validate()
        page = self._require_page()
        kwargs: dict[str, Any] = {"full_page": opts.full_page, "type": opts.image_format}
        if opts.quality is not None:
            kwargs["quality"] = opts.quality
        if opts.selector:
            locator = await page.query_selector(opts.selector)
            if locator is None:
                raise ElementNotFoundError(opts.selector)
            return bytes(await locator.screenshot(**kwargs))
        return bytes(await page.screenshot(**kwargs))
