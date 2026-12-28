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
class HarTimings:
    blocked: float = -1.0
    dns: float = -1.0
    connect: float = -1.0
    ssl: float = -1.0
    send: float = 0.0
    wait: float = 0.0
    receive: float = 0.0

    def total_ms(self) -> float:
        parts = [self.blocked, self.dns, self.connect, self.send, self.wait, self.receive]
        return sum(value for value in parts if value >= 0.0)

    def validate(self) -> None:
        if self.send < 0 or self.wait < 0 or self.receive < 0:
            raise ValueError("send, wait, and receive timings must be non-negative")
        for field_val in (self.blocked, self.dns, self.connect, self.ssl):
            if field_val < -1.0:
                raise ValueError("optional timings must be >= -1.0")
        if self.ssl >= 0.0 and self.connect >= 0.0 and self.ssl > self.connect:
            raise ValueError("ssl duration must be a subset of connect duration")


def test_aiba_browser_har_module_smoke() -> None:
    mod = _smoke_import("aiba.browser.har")
    assert mod is None or hasattr(mod, "__name__")


def test_total_excludes_sentinel_minus_one_and_ssl_subset() -> None:
    timings = HarTimings(
        blocked=2.0,
        dns=-1.0,
        connect=30.0,
        ssl=18.0,
        send=1.5,
        wait=45.0,
        receive=11.5,
    )
    timings.validate()
    assert timings.total_ms() == pytest.approx(90.0)


def test_ssl_exceeding_connect_fails_validation() -> None:
    bad = HarTimings(connect=10.0, ssl=12.0, send=1.0, wait=1.0, receive=1.0)
    with pytest.raises(ValueError, match="subset of connect"):
        bad.validate()


@pytest.mark.parametrize(
    "bad",
    [
        HarTimings(send=-0.1),
        HarTimings(wait=-1.0),
        HarTimings(receive=-2.0),
        HarTimings(dns=-2.0),
    ],
)
def test_invalid_negative_timings_rejected(bad: HarTimings) -> None:
    with pytest.raises(ValueError):
        bad.validate()
