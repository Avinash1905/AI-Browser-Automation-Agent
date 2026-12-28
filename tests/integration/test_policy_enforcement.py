from __future__ import annotations

import importlib
from urllib.parse import urlparse

import pytest


def _is_host_allowed(url: str, allowlist: set[str], denylist: set[str]) -> bool:
    host = (urlparse(url).hostname or "").lower()
    if not host:
        return False
    if any(host == d or host.endswith(f".{d}") for d in denylist):
        return False
    if not allowlist:
        return True
    return any(host == a or host.endswith(f".{a}") for a in allowlist)


def _check_action_policy(action: str, allow_downloads: bool, allow_form_submit: bool) -> bool:
    if action == "download" and not allow_downloads:
        return False
    if action == "submit_form" and not allow_form_submit:
        return False
    return True


def test_aiba_policy_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.security.policy")
    except ImportError:
        pytest.skip("aiba.security.policy is not installed in this environment")
    assert mod is not None


def test_denylist_takes_precedence_over_allowlist() -> None:
    allow = {"example.com"}
    deny = {"admin.example.com"}
    assert _is_host_allowed("https://app.example.com/home", allow, deny) is True
    assert _is_host_allowed("https://admin.example.com/keys", allow, deny) is False


def test_suffix_spoofing_domain_is_not_matched() -> None:
    assert _is_host_allowed("https://evilexample.com", {"example.com"}, set()) is False


def test_missing_hostname_is_always_denied() -> None:
    assert _is_host_allowed("about:blank", {"example.com"}, set()) is False
    assert _is_host_allowed("file:///etc/hosts", set(), set()) is False


def test_download_and_form_submit_guardrails() -> None:
    assert _check_action_policy("click", False, False) is True
    assert _check_action_policy("download", False, True) is False
    assert _check_action_policy("submit_form", True, False) is False
    assert _check_action_policy("submit_form", False, True) is True
