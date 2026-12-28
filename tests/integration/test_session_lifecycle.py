from __future__ import annotations

import importlib

import pytest


class FakeBrowserSession:
    def __init__(self) -> None:
        self.state = "new"
        self.current_url: str | None = None
        self.history: list[str] = []
        self.resources_released = False

    def open(self) -> None:
        if self.state != "new":
            raise RuntimeError(f"cannot open session in state {self.state}")
        self.state = "open"

    def navigate(self, url: str) -> None:
        if self.state != "open":
            raise RuntimeError(f"cannot navigate while session is {self.state}")
        self.current_url = url
        self.history.append(url)

    def close(self) -> None:
        if self.state == "closed":
            return  # Idempotent close.
        self.state = "closed"
        self.current_url = None
        self.resources_released = True


def test_aiba_session_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.runtime.session")
    except ImportError:
        pytest.skip("aiba.runtime.session is not installed in this environment")
    assert mod is not None


def test_open_navigate_close_happy_path() -> None:
    sess = FakeBrowserSession()
    sess.open()
    sess.navigate("https://app.test/home")
    sess.navigate("https://app.test/settings")
    assert sess.history == ["https://app.test/home", "https://app.test/settings"]
    assert sess.current_url == "https://app.test/settings"
    sess.close()
    assert sess.state == "closed"
    assert sess.resources_released is True


def test_navigate_before_open_or_after_close_fails() -> None:
    sess = FakeBrowserSession()
    with pytest.raises(RuntimeError, match="new"):
        sess.navigate("https://app.test")
    sess.open()
    sess.close()
    with pytest.raises(RuntimeError, match="closed"):
        sess.navigate("https://app.test")


def test_double_close_is_idempotent() -> None:
    sess = FakeBrowserSession()
    sess.open()
    sess.close()
    sess.close()
    assert sess.state == "closed"
    assert sess.resources_released is True


def test_reopening_closed_session_is_rejected() -> None:
    sess = FakeBrowserSession()
    sess.open()
    sess.close()
    with pytest.raises(RuntimeError, match="cannot open"):
        sess.open()
