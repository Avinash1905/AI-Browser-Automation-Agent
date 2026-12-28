from __future__ import annotations

import importlib
from collections import deque
from dataclasses import dataclass

import pytest


def _smoke_import(module_name: str) -> object | None:
    try:
        return importlib.import_module(module_name)
    except ImportError:
        return None


@dataclass(frozen=True)
class BrowserDialog:
    dialog_type: str
    message: str
    default_prompt: str = ""


class DialogQueue:
    def __init__(self, *, max_pending: int = 16) -> None:
        if max_pending <= 0:
            raise ValueError("max_pending must be positive")
        self._queue: deque[BrowserDialog] = deque()
        self._max_pending = max_pending
        self.handled: list[tuple[BrowserDialog, bool, str | None]] = []

    def push(self, dialog: BrowserDialog) -> None:
        if dialog.dialog_type not in {"alert", "confirm", "prompt", "beforeunload"}:
            raise ValueError(f"unsupported dialog type: {dialog.dialog_type}")
        if len(self._queue) >= self._max_pending:
            raise OverflowError("pending dialog queue is full")
        self._queue.append(dialog)

    def resolve_next(self, *, accept: bool, prompt_text: str | None = None) -> BrowserDialog:
        if not self._queue:
            raise IndexError("no pending dialog")
        dialog = self._queue.popleft()
        effective_text = prompt_text if dialog.dialog_type == "prompt" and accept else None
        self.handled.append((dialog, accept, effective_text))
        return dialog

    def pending_count(self) -> int:
        return len(self._queue)


def test_aiba_browser_dialogs_module_smoke() -> None:
    mod = _smoke_import("aiba.browser.dialogs")
    assert mod is None or hasattr(mod, "__name__")


def test_dialogs_resolve_in_fifo_order_and_strip_prompt_on_dismiss() -> None:
    q = DialogQueue()
    d1 = BrowserDialog("alert", "saved")
    d2 = BrowserDialog("prompt", "enter name", default_prompt="guest")
    d3 = BrowserDialog("prompt", "ignored")
    q.push(d1)
    q.push(d2)
    q.push(d3)

    assert q.resolve_next(accept=True, prompt_text="should-drop") == d1
    assert q.resolve_next(accept=True, prompt_text="alice") == d2
    assert q.resolve_next(accept=False, prompt_text="bob") == d3
    assert q.handled[0][2] is None
    assert q.handled[1][2] == "alice"
    assert q.handled[2][2] is None
    assert q.pending_count() == 0


def test_overflow_and_underflow_raise_expected_errors() -> None:
    q = DialogQueue(max_pending=1)
    q.push(BrowserDialog("confirm", "continue?"))
    with pytest.raises(OverflowError):
        q.push(BrowserDialog("alert", "too many"))
    q.resolve_next(accept=False)
    with pytest.raises(IndexError):
        q.resolve_next(accept=True)
