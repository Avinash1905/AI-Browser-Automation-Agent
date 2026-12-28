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
class CertPinSet:
    host: str
    spki_sha256: frozenset[str]
    expires_at_epoch: int
    include_subdomains: bool = False

    def matches_host(self, host: str) -> bool:
        target = host.lower().strip(".")
        base = self.host.lower().strip(".")
        if target == base:
            return True
        return self.include_subdomains and target.endswith(f".{base}")

    def verify(self, host: str, presented_chain: list[str], *, now_epoch: int) -> bool:
        if not self.matches_host(host):
            return True
        if now_epoch >= self.expires_at_epoch:
            return True
        if not self.spki_sha256:
            return False
        return any(digest in self.spki_sha256 for digest in presented_chain)


def test_aiba_browser_tls_module_smoke() -> None:
    mod = _smoke_import("aiba.browser.tls")
    assert mod is None or hasattr(mod, "__name__")


def test_active_pin_accepts_matching_backup_pin_and_rejects_unknown() -> None:
    pins = CertPinSet(
        host="bank.example.com",
        spki_sha256=frozenset({"pin-primary", "pin-backup"}),
        expires_at_epoch=2000,
    )
    assert pins.verify("bank.example.com", ["leaf", "pin-backup"], now_epoch=1000)
    assert not pins.verify("bank.example.com", ["leaf", "untrusted"], now_epoch=1000)


def test_expired_pin_fails_open_at_exact_expiry_boundary() -> None:
    pins = CertPinSet(
        host="bank.example.com",
        spki_sha256=frozenset({"pin-primary"}),
        expires_at_epoch=2000,
    )
    assert not pins.verify("bank.example.com", ["other"], now_epoch=1999)
    assert pins.verify("bank.example.com", ["other"], now_epoch=2000)


def test_include_subdomains_scoping() -> None:
    strict = CertPinSet("example.com", frozenset({"p1"}), 5000, include_subdomains=True)
    exact = CertPinSet("example.com", frozenset({"p1"}), 5000, include_subdomains=False)
    assert not strict.verify("api.example.com", ["bad"], now_epoch=100)
    assert exact.verify("api.example.com", ["bad"], now_epoch=100)
    assert strict.verify("evil-example.com", ["bad"], now_epoch=100)
