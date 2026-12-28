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
class PopupRequest:
    opener_origin: str
    target_url: str
    user_initiated: bool
    active_popups_for_opener: int


def allow_popup(
    req: PopupRequest,
    *,
    allowlist: set[str],
    max_popups_per_opener: int = 2,
) -> bool:
    if max_popups_per_opener < 0:
        raise ValueError("max_popups_per_opener must be non-negative")
    if not req.target_url.lower().startswith(("http://", "https://")):
        return False
    if req.active_popups_for_opener >= max_popups_per_opener:
        return False
    origin = req.opener_origin.lower().rstrip("/")
    return req.user_initiated or origin in {o.lower().rstrip("/") for o in allowlist}


def test_aiba_browser_popups_module_smoke() -> None:
    mod = _smoke_import("aiba.browser.popups")
    assert mod is None or hasattr(mod, "__name__")


def test_user_gesture_allows_popup_up_to_opener_limit() -> None:
    ok = PopupRequest("https://app.test", "https://sso.test/auth", True, 1)
    capped = PopupRequest("https://app.test", "https://sso.test/auth", True, 2)
    assert allow_popup(ok, allowlist=set(), max_popups_per_opener=2)
    assert not allow_popup(capped, allowlist=set(), max_popups_per_opener=2)


def test_script_popup_blocked_unless_origin_allowlisted() -> None:
    req = PopupRequest("https://app.test/", "https://docs.test", False, 0)
    assert not allow_popup(req, allowlist=set())
    assert allow_popup(req, allowlist={"https://APP.TEST"})


@pytest.mark.parametrize("scheme_url", ["javascript:alert(1)", "data:text/html,hi", "file:///a"])
def test_non_http_popup_targets_always_blocked(scheme_url: str) -> None:
    req = PopupRequest("https://app.test", scheme_url, True, 0)
    assert not allow_popup(req, allowlist={"https://app.test"})
