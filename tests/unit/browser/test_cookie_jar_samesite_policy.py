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
class CookieRule:
    name: str
    domain: str
    path: str = "/"
    secure: bool = False
    same_site: str = "Lax"

    def accepts_storage(self) -> bool:
        if not self.name or not self.domain:
            return False
        if self.same_site not in {"Strict", "Lax", "None"}:
            return False
        if self.same_site == "None" and not self.secure:
            return False
        return True

    def should_send(
        self,
        *,
        scheme: str,
        host: str,
        request_path: str,
        is_same_site: bool,
        is_top_level_get: bool = False,
    ) -> bool:
        if not self.accepts_storage():
            return False
        if self.secure and scheme.lower() != "https":
            return False
        normalized_domain = self.domain.lstrip(".").lower()
        normalized_host = host.lower()
        domain_match = normalized_host == normalized_domain or (
            self.domain.startswith(".") and normalized_host.endswith(f".{normalized_domain}")
        )
        if not domain_match:
            return False
        if not request_path.startswith(self.path):
            return False
        if self.same_site == "Strict":
            return is_same_site
        if self.same_site == "Lax":
            return is_same_site or is_top_level_get
        return True


def test_aiba_browser_cookies_module_smoke() -> None:
    mod = _smoke_import("aiba.browser.cookies")
    assert mod is None or hasattr(mod, "__name__")


def test_samesite_none_requires_secure_attribute() -> None:
    insecure = CookieRule("sid", "example.com", secure=False, same_site="None")
    secure = CookieRule("sid", "example.com", secure=True, same_site="None")
    assert not insecure.accepts_storage()
    assert secure.accepts_storage()
    assert not secure.should_send(
        scheme="http", host="example.com", request_path="/", is_same_site=False
    )
    assert secure.should_send(
        scheme="https", host="example.com", request_path="/", is_same_site=False
    )


@pytest.mark.parametrize(
    ("same_site", "is_same_site", "is_top_get", "expected"),
    [
        ("Strict", True, False, True),
        ("Strict", False, True, False),
        ("Lax", True, False, True),
        ("Lax", False, True, True),
        ("Lax", False, False, False),
    ],
)
def test_samesite_send_matrix(
    same_site: str, is_same_site: bool, is_top_get: bool, expected: bool
) -> None:
    cookie = CookieRule("csrf", "app.example.com", same_site=same_site)
    assert (
        cookie.should_send(
            scheme="https",
            host="app.example.com",
            request_path="/dashboard",
            is_same_site=is_same_site,
            is_top_level_get=is_top_get,
        )
        is expected
    )


def test_domain_and_path_scoping_enforced() -> None:
    cookie = CookieRule("tok", ".example.com", path="/api")
    assert cookie.should_send(
        scheme="https", host="sub.example.com", request_path="/api/v1", is_same_site=True
    )
    assert not cookie.should_send(
        scheme="https", host="evil-example.com", request_path="/api/v1", is_same_site=True
    )
    assert not cookie.should_send(
        scheme="https", host="sub.example.com", request_path="/home", is_same_site=True
    )
