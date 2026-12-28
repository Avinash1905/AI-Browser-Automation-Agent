"""Pointer action handlers: click, double-click, right-click, and hover."""

from __future__ import annotations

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
from aiba.browser.base import ElementInfo, ElementNotFoundError


class MouseButton(str, enum.Enum):
    LEFT = "left"
    RIGHT = "right"
    MIDDLE = "middle"


@dataclass(slots=True)
class Point:
    """Viewport coordinate pair in CSS pixels."""

    x: float
    y: float

    def to_dict(self) -> dict[str, float]:
        return {"x": round(self.x, 2), "y": round(self.y, 2)}


@dataclass(slots=True)
class PointerOptions:
    """Validated options shared by pointer actions."""

    button: MouseButton = MouseButton.LEFT
    click_count: int = 1
    delay_ms: int = 0
    offset_x: float | None = None
    offset_y: float | None = None
    force: bool = False
    modifiers: tuple[str, ...] = ()

    @classmethod
    def from_params(cls, params: dict[str, Any], *, default_button: MouseButton = MouseButton.LEFT, default_clicks: int = 1) -> PointerOptions:
        raw_button = str(params.get("button", default_button.value)).lower()
        try:
            button = MouseButton(raw_button)
        except ValueError as exc:
            raise ActionValidationError(f"Invalid mouse button: {raw_button!r}") from exc
        click_count = int(params.get("click_count", default_clicks))
        if click_count <= 0 or click_count > 3:
            raise ActionValidationError(f"click_count must be between 1 and 3, got {click_count}")
        delay_ms = int(params.get("delay_ms", 0))
        if delay_ms < 0:
            raise ActionValidationError("delay_ms must be non-negative.")
        raw_mods = params.get("modifiers", ())
        modifiers = tuple(str(m) for m in raw_mods) if isinstance(raw_mods, (list, tuple)) else ()
        return cls(
            button=button,
            click_count=click_count,
            delay_ms=delay_ms,
            offset_x=float(params["offset_x"]) if params.get("offset_x") is not None else None,
            offset_y=float(params["offset_y"]) if params.get("offset_y") is not None else None,
            force=bool(params.get("force", False)),
            modifiers=modifiers,
        )


def resolve_target_point(element: ElementInfo, options: PointerOptions) -> Point | None:
    """Compute click/hover coordinates from an element's bounding box."""
    box = element.bounding_box
    if not box:
        return None
    x = float(box.get("x", 0.0))
    y = float(box.get("y", 0.0))
    width = float(box.get("width", 0.0))
    height = float(box.get("height", 0.0))
    if options.offset_x is not None or options.offset_y is not None:
        return Point(x + (options.offset_x or 0.0), y + (options.offset_y or 0.0))
    return Point(x + width / 2.0, y + height / 2.0)


def _check_interactable(element: ElementInfo | None, selector: str, *, force: bool) -> ElementInfo:
    if element is None:
        raise ElementNotFoundError(selector)
    if not force:
        if not element.visible:
            raise ActionValidationError(f"Element '{selector}' is not visible.")
        if not element.enabled:
            raise ActionValidationError(f"Element '{selector}' is disabled.")
    return element


class ClickHandler:
    """Executes single-click actions on DOM elements."""

    async def handle(self, spec: ActionSpec, ctx: ActionContext) -> ActionResult:
        selector = spec.require_selector()
        opts = PointerOptions.from_params(spec.params, default_button=MouseButton.LEFT, default_clicks=1)
        timeout_ms = ctx.resolve_timeout(spec)
        element = _check_interactable(await ctx.driver.query_selector(selector), selector, force=opts.force)
        point = resolve_target_point(element, opts)

        if opts.button == MouseButton.LEFT and opts.click_count == 1 and not opts.modifiers:
            await ctx.driver.click(selector, timeout_ms=timeout_ms)
        else:
            await ctx.driver.evaluate(
                "({selector, button, clickCount, modifiers}) => { "
                "const el = document.querySelector(selector); if (!el) return false; "
                "el.dispatchEvent(new MouseEvent('click', {bubbles: true, button, detail: clickCount})); "
                "return true; }",
                {
                    "selector": selector,
                    "button": 0 if opts.button == MouseButton.LEFT else (1 if opts.button == MouseButton.MIDDLE else 2),
                    "clickCount": opts.click_count,
                    "modifiers": list(opts.modifiers),
                },
            )
        return ActionResult.success(
            spec,
            data={
                "selector": selector,
                "button": opts.button.value,
                "click_count": opts.click_count,
                "point": point.to_dict() if point else None,
            },
        )


class DoubleClickHandler:
    """Executes double-click actions on DOM elements."""

    async def handle(self, spec: ActionSpec, ctx: ActionContext) -> ActionResult:
        selector = spec.require_selector()
        opts = PointerOptions.from_params(spec.params, default_button=MouseButton.LEFT, default_clicks=2)
        element = _check_interactable(await ctx.driver.query_selector(selector), selector, force=opts.force)
        point = resolve_target_point(element, opts)
        await ctx.driver.evaluate(
            "(selector) => { "
            "const el = document.querySelector(selector); if (!el) return false; "
            "el.dispatchEvent(new MouseEvent('dblclick', {bubbles: true, detail: 2})); "
            "return true; }",
            selector,
        )
        return ActionResult.success(
            spec,
            data={"selector": selector, "click_count": 2, "point": point.to_dict() if point else None},
        )


class RightClickHandler:
    """Executes context-menu (secondary button) clicks on DOM elements."""

    async def handle(self, spec: ActionSpec, ctx: ActionContext) -> ActionResult:
        selector = spec.require_selector()
        opts = PointerOptions.from_params(spec.params, default_button=MouseButton.RIGHT, default_clicks=1)
        element = _check_interactable(await ctx.driver.query_selector(selector), selector, force=opts.force)
        point = resolve_target_point(element, opts)
        await ctx.driver.evaluate(
            "(selector) => { "
            "const el = document.querySelector(selector); if (!el) return false; "
            "el.dispatchEvent(new MouseEvent('contextmenu', {bubbles: true, button: 2})); "
            "return true; }",
            selector,
        )
        return ActionResult.success(
            spec,
            data={"selector": selector, "button": MouseButton.RIGHT.value, "point": point.to_dict() if point else None},
        )


class HoverHandler:
    """Dispatches pointer hover events onto a target DOM element."""

    async def handle(self, spec: ActionSpec, ctx: ActionContext) -> ActionResult:
        selector = spec.require_selector()
        opts = PointerOptions.from_params(spec.params)
        element = _check_interactable(await ctx.driver.query_selector(selector), selector, force=opts.force)
        point = resolve_target_point(element, opts)
        await ctx.driver.evaluate(
            "(selector) => { "
            "const el = document.querySelector(selector); if (!el) return false; "
            "el.dispatchEvent(new MouseEvent('mouseenter', {bubbles: false})); "
            "el.dispatchEvent(new MouseEvent('mouseover', {bubbles: true})); "
            "return true; }",
            selector,
        )
        return ActionResult.success(
            spec,
            data={"selector": selector, "hovered": True, "point": point.to_dict() if point else None},
        )


def make_pointer_handlers() -> dict[ActionKind, Any]:
    """Return a mapping of pointer :class:`ActionKind` values to handlers."""
    return {
        ActionKind.CLICK: ClickHandler(),
        ActionKind.DOUBLE_CLICK: DoubleClickHandler(),
        ActionKind.RIGHT_CLICK: RightClickHandler(),
        ActionKind.HOVER: HoverHandler(),
    }
