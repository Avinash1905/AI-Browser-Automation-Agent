from __future__ import annotations

import asyncio
import contextvars
import importlib
from contextlib import contextmanager
from typing import Iterator

import pytest

_correlation_id: contextvars.ContextVar[str | None] = contextvars.ContextVar("aiba_correlation_id", default=None)


def get_correlation_id() -> str | None:
    return _correlation_id.get()


@contextmanager
def bind_correlation_id(value: str) -> Iterator[str]:
    if not value or not value.strip():
        raise ValueError("correlation_id must be non-empty")
    token = _correlation_id.set(value.strip())
    try:
        yield value.strip()
    finally:
        _correlation_id.reset(token)


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.core.logging")
    except ImportError:
        pytest.skip("aiba.core.logging is not importable in this environment")
    assert mod is not None


def test_correlation_id_restores_previous_value() -> None:
    assert get_correlation_id() is None
    with bind_correlation_id("outer-1"):
        assert get_correlation_id() == "outer-1"
        with bind_correlation_id("inner-2"):
            assert get_correlation_id() == "inner-2"
        assert get_correlation_id() == "outer-1"
    assert get_correlation_id() is None


def test_correlation_id_resets_even_on_exception() -> None:
    with pytest.raises(RuntimeError, match="boom"):
        with bind_correlation_id("err-ctx"):
            assert get_correlation_id() == "err-ctx"
            raise RuntimeError("boom")
    assert get_correlation_id() is None


@pytest.mark.parametrize("bad", ["", "   "])
def test_blank_correlation_id_rejected(bad: str) -> None:
    with pytest.raises(ValueError, match="non-empty"):
        with bind_correlation_id(bad):
            pass


def test_async_tasks_isolate_correlation_ids() -> None:
    async def worker(cid: str, delay: float) -> tuple[str, str | None]:
        with bind_correlation_id(cid):
            await asyncio.sleep(delay)
            return cid, get_correlation_id()

    async def run() -> list[tuple[str, str | None]]:
        return await asyncio.gather(worker("req-a", 0.01), worker("req-b", 0.005))

    results = asyncio.run(run())
    assert results == [("req-a", "req-a"), ("req-b", "req-b")]
    assert get_correlation_id() is None
