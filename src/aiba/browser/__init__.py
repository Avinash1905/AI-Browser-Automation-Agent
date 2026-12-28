"""Browser automation driver protocols and session primitives."""

from __future__ import annotations

from aiba.browser.base import (
    BrowserConfig,
    BrowserDriver,
    BrowserError,
    BrowserSession,
    ElementInfo,
    ElementNotFoundError,
    NavigationError,
    NavigationOptions,
    PageSnapshot,
    ScreenshotOptions,
    SessionState,
    SessionStateError,
    TimeoutError,
)

__all__ = [
    "BrowserConfig",
    "BrowserDriver",
    "BrowserError",
    "BrowserSession",
    "ElementInfo",
    "ElementNotFoundError",
    "NavigationError",
    "NavigationOptions",
    "PageSnapshot",
    "ScreenshotOptions",
    "SessionState",
    "SessionStateError",
    "TimeoutError",
]
