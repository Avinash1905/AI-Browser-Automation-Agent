"""Scrolling, touch swipe, and infinite-scroll pagination helpers."""

from __future__ import annotations

import asyncio
import enum
from dataclasses import dataclass
from typing import Any

from aiba.actions.base import (
    ActionContext,
    ActionKind,
    ActionResult,
    ActionSpec,
    ActionValidationError,
)
from aiba.browser.base import BrowserDriver


class ScrollDirection(str, enum.Enum):
    UP = "up"
    DOWN = "down"
    LEFT = "left"
    RIGHT = "right"
    TOP = "top"
    BOTTOM = "bottom"


@dataclass(slots=True)
class ScrollVector:
    """Relative pixel delta for a scroll or swipe operation."""

    dx: int = 0
    dy: int = 0

    def to_dict(self) -> dict[str, int]:
        return {"dx": self.dx, "dy": self.dy}


def compute_scroll_vector(direction: ScrollDirection, amount: int) -> ScrollVector:
    """Convert a direction and positive pixel magnitude to a signed vector."""
    if amount <= 0:
        raise ActionValidationError(f"Scroll amount must be positive, got {amount}")
    if direction == ScrollDirection.DOWN:
        return ScrollVector(dx=0, dy=amount)
    if direction == ScrollDirection.UP:
        return ScrollVector(dx=0, dy=-amount)
    if direction == ScrollDirection.RIGHT:
        return ScrollVector(dx=amount, dy=0)
    if direction == ScrollDirection.LEFT:
        return ScrollVector(dx=-amount, dy=0)
    return ScrollVector(dx=0, dy=0)


class ScrollHandler:
    """Scrolls either the window or a specific container element."""

    async def handle(self, spec: ActionSpec, ctx: ActionContext) -> ActionResult:
        raw_dir = str(spec.params.get("direction", "down")).lower()
        try:
            direction = ScrollDirection(raw_dir)
        except ValueError as exc:
            raise ActionValidationError(f"Invalid scroll direction: {raw_dir!r}") from exc

        amount = int(spec.params.get("amount", 600))
        behavior = str(spec.params.get("behavior", "instant"))
        if behavior not in ("instant", "smooth", "auto"):
            raise ActionValidationError(f"Invalid scroll behavior: {behavior!r}")

        if direction in (ScrollDirection.TOP, ScrollDirection.BOTTOM):
            position = "top" if direction == ScrollDirection.TOP else "bottom"
            result = await ctx.driver.evaluate(
                "({selector, position, behavior}) => { "
                "const el = selector ? document.querySelector(selector) : document.scrollingElement; "
                "if (!el) return null; "
                "const top = position === 'top' ? 0 : el.scrollHeight; "
                "el.scrollTo({top, behavior}); "
                "return {scrollTop: el.scrollTop, scrollHeight: el.scrollHeight}; }",
                {"selector": spec.selector, "position": position, "behavior": behavior},
            )
            return ActionResult.success(
                spec,
                data={"direction": direction.value, "selector": spec.selector, "state": result},
            )

        vec = compute_scroll_vector(direction, amount)
        result = await ctx.driver.evaluate(
            "({selector, dx, dy, behavior}) => { "
            "const el = selector ? document.querySelector(selector) : window; "
            "if (!el) return null; "
            "el.scrollBy({left: dx, top: dy, behavior}); "
            "return {dx, dy}; }",
            {"selector": spec.selector, "dx": vec.dx, "dy": vec.dy, "behavior": behavior},
        )
        return ActionResult.success(
            spec,
            data={"direction": direction.value, "vector": vec.to_dict(), "selector": spec.selector, "state": result},
        )


class SwipeHandler:
    """Simulates a directional swipe gesture across a selector or viewport."""

    async def handle(self, spec: ActionSpec, ctx: ActionContext) -> ActionResult:
        raw_dir = str(spec.params.get("direction", "left")).lower()
        try:
            direction = ScrollDirection(raw_dir)
        except ValueError as exc:
            raise ActionValidationError(f"Invalid swipe direction: {raw_dir!r}") from exc
        if direction in (ScrollDirection.TOP, ScrollDirection.BOTTOM):
            raise ActionValidationError(f"Swipe direction must be up, down, left, or right; got {raw_dir!r}")

        distance = int(spec.params.get("distance", 300))
        steps = int(spec.params.get("steps", 8))
        if steps <= 0:
            raise ActionValidationError("Swipe steps must be positive.")
        vec = compute_scroll_vector(direction, distance)
        # Swipe left scrolls content right (invert delta for natural scrolling).
        scroll_dx, scroll_dy = -vec.dx, -vec.dy
        await ctx.driver.evaluate(
            "({selector, dx, dy, steps}) => { "
            "const el = selector ? document.querySelector(selector) : window; "
            "if (!el) return false; "
            "for (let i = 0; i < steps; i++) el.scrollBy(dx / steps, dy / steps); "
            "return true; }",
            {"selector": spec.selector, "dx": scroll_dx, "dy": scroll_dy, "steps": steps},
        )
        return ActionResult.success(
            spec,
            data={"direction": direction.value, "distance": distance, "steps": steps, "selector": spec.selector},
        )


@dataclass(slots=True)
class InfiniteScrollReport:
    """Summary produced by :class:`InfiniteScrollLoader`."""

    iterations: int
    initial_height: int
    final_height: int
    stabilized: bool

    @property
    def grew_by(self) -> int:
        return max(0, self.final_height - self.initial_height)


class InfiniteScrollLoader:
    """Repeatedly scrolls to the bottom of a page until height stops growing."""

    def __init__(
        self,
        *,
        max_iterations: int = 10,
        pause_seconds: float = 0.5,
        stable_rounds: int = 2,
    ) -> None:
        if max_iterations <= 0:
            raise ValueError("max_iterations must be positive.")
        if pause_seconds < 0:
            raise ValueError("pause_seconds must be non-negative.")
        if stable_rounds <= 0:
            raise ValueError("stable_rounds must be positive.")
        self.max_iterations = max_iterations
        self.pause_seconds = pause_seconds
        self.stable_rounds = stable_rounds

    async def _read_height(self, driver: BrowserDriver) -> int:
        raw = await driver.evaluate("() => document.scrollingElement ? document.scrollingElement.scrollHeight : 0")
        return int(raw or 0)

    async def load(self, driver: BrowserDriver) -> InfiniteScrollReport:
        initial_height = await self._read_height(driver)
        last_height = initial_height
        unchanged = 0
        iterations = 0

        for _ in range(self.max_iterations):
            iterations += 1
            await driver.evaluate(
                "() => { const el = document.scrollingElement; if (el) el.scrollTo(0, el.scrollHeight); }"
            )
            if self.pause_seconds > 0:
                await asyncio.sleep(self.pause_seconds)
            current_height = await self._read_height(driver)
            if current_height <= last_height:
                unchanged += 1
                if unchanged >= self.stable_rounds:
                    return InfiniteScrollReport(
                        iterations=iterations,
                        initial_height=initial_height,
                        final_height=current_height,
                        stabilized=True,
                    )
            else:
                unchanged = 0
            last_height = current_height

        return InfiniteScrollReport(
            iterations=iterations,
            initial_height=initial_height,
            final_height=last_height,
            stabilized=False,
        )


def make_scrolling_handlers() -> dict[ActionKind, Any]:
    """Return mapping of scrolling :class:`ActionKind` values to handlers."""
    return {
        ActionKind.SCROLL: ScrollHandler(),
        ActionKind.SWIPE: SwipeHandler(),
    }
