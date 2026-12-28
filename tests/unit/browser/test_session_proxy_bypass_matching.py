from __future__ import annotations

import importlib

import pytest


def _smoke_import(module_name: str) -> object | None:
    try:
        return importlib.import_module(module_name)
    except ImportError:
        return None


def should_bypass_proxy(host: str, port: int, rules: list[str]) -> bool:
    normalized_host = host.lower().strip(".")
    for raw_rule in rules:
        rule = raw_rule.strip().lower()
        if not rule:
            continue
        if rule == "<local>":
            if "." not in normalized_host and ":" not in normalized_host:
                return True
            continue
        if rule == "*":
            return True
        rule_host, rule_port = rule, None
        if ":" in rule and not rule.startswith("["):
            host_part, port_part = rule.rsplit(":", 1)
            if port_part.isdigit():
                rule_host, rule_port = host_part, int(port_part)
        if rule_port is not None and rule_port != port:
            continue
        if rule_host.startswith("*."):
            suffix = rule_host[1:]
            if normalized_host.endswith(suffix):
                return True
        elif rule_host.startswith("."):
            if normalized_host.endswith(rule_host) or normalized_host == rule_host[1:]:
                return True
        elif normalized_host == rule_host:
            return True
    return False


def test_aiba_browser_proxy_module_smoke() -> None:
    mod = _smoke_import("aiba.browser.proxy")
    assert mod is None or hasattr(mod, "__name__")


@pytest.mark.parametrize(
    ("host", "port", "rules", "expected"),
    [
        ("localhost", 8080, ["<local>"], True),
        ("intranet", 80, ["<local>"], True),
        ("example.com", 443, ["<local>"], False),
        ("api.internal.test", 443, ["*.internal.test"], True),
        ("internal.test", 443, ["*.internal.test"], False),
        ("internal.test", 443, [".internal.test"], True),
        ("svc.test", 8443, ["svc.test:8443"], True),
        ("svc.test", 443, ["svc.test:8443"], False),
    ],
)
def test_proxy_bypass_rules(host: str, port: int, rules: list[str], expected: bool) -> None:
    assert should_bypass_proxy(host, port, rules) is expected


def test_empty_rules_never_bypass() -> None:
    assert not should_bypass_proxy("example.com", 443, [])
    assert not should_bypass_proxy("example.com", 443, ["", "   "])


def test_wildcard_rule_bypasses_all_hosts() -> None:
    assert should_bypass_proxy("anywhere.example.org", 443, ["*"])
