"""Smart wait conditions and async polling engine for browser automation."""

from __future__ import annotations

import asyncio
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from aiba.actions.base import (
    ActionContext,
    ActionKind,
    ActionResult,
    ActionSpec,
    ActionValidationError,
)
from aiba.browser.base import BrowserDriver, TimeoutError as BrowserTimeoutError

WaitPredicate = Callable[[BrowserDriver], Awaitable[bool]]


@dataclass(slots=True)
class PollPolicy:
    """Controls polling cadence and timeout when awaiting a condition."""

    timeout_ms: int = 10_000
    initial_interval_ms: int = 50
    max_interval_ms: int = 500
    backoff_factor: float = 1.5

    def validate(self) -> None:
        if self.timeout_ms <= 0:
            raise ValueError("timeout_ms must be positive.")
        if self.initial_interval_ms <= 0 or self.max_interval_ms < self.initial_interval_ms:
            raise ValueError("Invalid polling interval bounds.")
        if self.backoff_factor < 1.0:
            raise ValueError("backoff_factor must be >= 1.0.")


@dataclass(slots=True)
class WaitOutcome:
    """Diagnostic summary returned after a wait finishes successfully."""

    condition: str
    elapsed_ms: float
    attempts: int


async def wait_for(
    driver: BrowserDriver,
    predicate: WaitPredicate,
    *,
    description: str = "custom condition",
    policy: PollPolicy | None = None,
) -> WaitOutcome:
    """Poll ``predicate(driver)`` until it returns ``True`` or times out."""
    cfg = policy or PollPolicy()
    cfg.validate()
    deadline = time.monotonic() + (cfg.timeout_ms / 1000.0)
    started = time.monotonic()
    interval = cfg.initial_interval_ms / 1000.0
    max_interval = cfg.max_interval_ms / 1000.0
    attempts = 0

    while True:
        attempts += 1
        if await predicate(driver):
            return WaitOutcome(
                condition=description,
                elapsed_ms=(time.monotonic() - started) * 1000.0,
                attempts=attempts,
            )
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise BrowserTimeoutError(f"wait_for({description})", cfg.timeout_ms)
        await asyncio.sleep(min(interval, remaining))
        interval = min(max_interval, interval * cfg.backoff_factor)


def element_present(selector: str) -> WaitPredicate:
    async def _check(driver: BrowserDriver) -> bool:
        return (await driver.query_selector(selector)) is not None

    return _check


def element_visible(selector: str) -> WaitPredicate:
    async def _check(driver: BrowserDriver) -> bool:
        el = await driver.query_selector(selector)
        return el is not None and el.visible

    return _check


def element_hidden(selector: str) -> WaitPredicate:
    async def _check(driver: BrowserDriver) -> bool:
        el = await driver.query_selector(selector)
        return el is None or not el.visible

    return _check


def element_enabled(selector: str) -> WaitPredicate:
    async def _check(driver: BrowserDriver) -> bool:
        el = await driver.query_selector(selector)
        return el is not None and el.visible and el.enabled

    return _check


def text_contains(expected: str, *, selector: str | None = None, case_sensitive: bool = True) -> WaitPredicate:
    needle = expected if case_sensitive else expected.lower()

    async def _check(driver: BrowserDriver) -> bool:
        if selector is not None:
            el = await driver.query_selector(selector)
            if el is None:
                return False
            haystack = el.text if case_sensitive else el.text.lower()
        else:
            raw = await driver.content()
            haystack = raw if case_sensitive else raw.lower()
        return needle in haystack

    return _check


def url_matches(pattern: str, *, regex: bool = False) -> WaitPredicate:
    compiled = re.compile(pattern) if regex else None

    async def _check(driver: BrowserDriver) -> bool:
        url = await driver.current_url()
        if compiled is not None:
            return compiled.search(url) is not None
        return pattern in url

    return _check


def all_of(*predicates: WaitPredicate) -> WaitPredicate:
    async def _check(driver: BrowserDriver) -> bool:
        for pred in predicates:
            if not await pred(driver):
                return False
        return True

    return _check


def any_of(*predicates: WaitPredicate) -> WaitPredicate:
    async def _check(driver: BrowserDriver) -> bool:
        for pred in predicates:
            if await pred(driver):
                return True
        return False

    return _check


class WaitHandler:
    """Action handler translating declarative wait specs into polling checks."""

    async def handle(self, spec: ActionSpec, ctx: ActionContext) -> ActionResult:
        condition_type = str(spec.params.get("condition", "visible")).lower()
        timeout_ms = ctx.resolve_timeout(spec)
        poll_ms = int(spec.params.get("poll_ms", 50))
        policy = PollPolicy(
            timeout_ms=timeout_ms,
            initial_interval_ms=min(poll_ms, timeout_ms),
            max_interval_ms=max(poll_ms, min(500, timeout_ms)),
        )

        if condition_type == "delay":
            ms = int(spec.params.get("ms", 100))
            if ms < 0:
                raise ActionValidationError("Delay 'ms' must be non-negative.")
            await asyncio.sleep(ms / 1000.0)
            return ActionResult.success(spec, data={"condition": "delay", "elapsed_ms": float(ms), "attempts": 1})

        if condition_type == "present":
            selector = spec.require_selector()
            pred = element_present(selector)
            desc = f"present:{selector}"
        elif condition_type == "visible":
            selector = spec.require_selector()
            pred = element_visible(selector)
            desc = f"visible:{selector}"
        elif condition_type == "hidden":
            selector = spec.require_selector()
            pred = element_hidden(selector)
            desc = f"hidden:{selector}"
        elif condition_type == "enabled":
            selector = spec.require_selector()
            pred = element_enabled(selector)
            desc = f"enabled:{selector}"
        elif condition_type == "text":
            expected = str(spec.require_param("text"))
            pred = text_contains(expected, selector=spec.selector, case_sensitive=bool(spec.params.get("case_sensitive", True)))
            desc = f"text:{expected}"
        elif condition_type == "url":
            pattern = str(spec.require_param("pattern"))
            pred = url_matches(pattern, regex=bool(spec.params.get("regex", False)))
            desc = f"url:{pattern}"
        else:
            raise ActionValidationError(f"Unsupported wait condition: {condition_type!r}")

        outcome = await wait_for(ctx.driver, pred, description=desc, policy=policy)
        return ActionResult.success(
            spec,
            data={"condition": outcome.condition, "elapsed_ms": round(outcome.elapsed_ms, 2), "attempts": outcome.attempts},
        )


def make_wait_handlers() -> dict[ActionKind, Any]:
    """Return mapping of wait :class:`ActionKind` values to handlers."""
    return {ActionKind.WAIT: WaitHandler()}
