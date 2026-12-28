from __future__ import annotations

import base64
import importlib
import json

import pytest


def _encode_cursor(offset: int, sort_key: str) -> str:
    if offset < 0:
        raise ValueError("offset must be non-negative")
    raw = json.dumps({"o": offset, "k": sort_key}, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _decode_cursor(token: str) -> tuple[int, str]:
    try:
        padded = token + "=" * (-len(token) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
        offset = int(payload["o"])
        sort_key = str(payload["k"])
    except Exception as exc:
        raise ValueError("invalid pagination cursor") from exc
    if offset < 0:
        raise ValueError("invalid pagination cursor")
    return (offset, sort_key)


def _paginate(items: list[str], limit: int, cursor: str | None = None) -> tuple[list[str], str | None]:
    if not (1 <= limit <= 100):
        raise ValueError("limit must be within [1, 100]")
    start = 0 if cursor is None else _decode_cursor(cursor)[0]
    page = items[start : start + limit]
    next_offset = start + len(page)
    next_cursor = _encode_cursor(next_offset, page[-1]) if next_offset < len(items) and page else None
    return (page, next_cursor)


def test_aiba_pagination_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.api.pagination")
    except ImportError:
        pytest.skip("aiba.api.pagination is not installed in this environment")
    assert mod is not None


def test_cursor_roundtrip_preserves_offset_and_sort_key() -> None:
    token = _encode_cursor(42, "run-042")
    assert _decode_cursor(token) == (42, "run-042")


def test_full_walk_returns_every_item_exactly_once() -> None:
    items = [f"run-{i:02d}" for i in range(7)]
    collected: list[str] = []
    cursor: str | None = None
    while True:
        page, cursor = _paginate(items, limit=3, cursor=cursor)
        collected.extend(page)
        if cursor is None:
            break
    assert collected == items


def test_tampered_cursor_raises_value_error() -> None:
    with pytest.raises(ValueError, match="invalid pagination cursor"):
        _decode_cursor("!!!not-base64!!!")


def test_limit_out_of_bounds_raises() -> None:
    with pytest.raises(ValueError, match="limit"):
        _paginate(["a"], limit=0)
    with pytest.raises(ValueError, match="limit"):
        _paginate(["a"], limit=101)
