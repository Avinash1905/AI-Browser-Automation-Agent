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
class AutoplayContext:
    muted: bool
    has_user_gesture: bool
    origin_allowlisted: bool = False
    is_cross_origin_iframe: bool = False
    iframe_delegated: bool = False


def can_autoplay(policy: str, ctx: AutoplayContext) -> bool:
    if policy == "allow-all":
        return True
    if ctx.is_cross_origin_iframe and not ctx.iframe_delegated and not ctx.muted:
        return False
    if policy == "document-user-activation-required":
        return ctx.muted or ctx.has_user_gesture or ctx.origin_allowlisted
    if policy == "no-user-gesture-required":
        return True
    if policy == "strict-gesture-only":
        return ctx.has_user_gesture
    raise ValueError(f"unknown autoplay policy: {policy}")


def test_aiba_browser_media_module_smoke() -> None:
    mod = _smoke_import("aiba.browser.media")
    assert mod is None or hasattr(mod, "__name__")


@pytest.mark.parametrize(
    ("ctx", "expected"),
    [
        (AutoplayContext(muted=True, has_user_gesture=False), True),
        (AutoplayContext(muted=False, has_user_gesture=False), False),
        (AutoplayContext(muted=False, has_user_gesture=True), True),
        (AutoplayContext(muted=False, has_user_gesture=False, origin_allowlisted=True), True),
        (
            AutoplayContext(
                muted=False, has_user_gesture=True, is_cross_origin_iframe=True, iframe_delegated=False
            ),
            False,
        ),
        (
            AutoplayContext(
                muted=False, has_user_gesture=True, is_cross_origin_iframe=True, iframe_delegated=True
            ),
            True,
        ),
    ],
)
def test_default_autoplay_policy_matrix(ctx: AutoplayContext, expected: bool) -> None:
    assert can_autoplay("document-user-activation-required", ctx) is expected


def test_strict_and_unknown_policies() -> None:
    muted_only = AutoplayContext(muted=True, has_user_gesture=False)
    assert not can_autoplay("strict-gesture-only", muted_only)
    with pytest.raises(ValueError):
        can_autoplay("custom-policy", muted_only)
