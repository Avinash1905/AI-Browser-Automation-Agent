from __future__ import annotations

import importlib

import pytest


def _format_sse(data: str, event: str | None = None, event_id: str | None = None) -> str:
    lines: list[str] = []
    if event_id is not None:
        lines.append(f"id: {event_id}")
    if event is not None:
        lines.append(f"event: {event}")
    for line in data.splitlines() or [""]:
        lines.append(f"data: {line}")
    return "\n".join(lines) + "\n\n"


def _parse_sse(frame: str) -> dict[str, str]:
    event = "message"
    event_id = ""
    data_lines: list[str] = []
    for line in frame.strip("\n").splitlines():
        if line.startswith(":"):
            continue
        key, _, value = line.partition(":")
        value = value.lstrip(" ")
        if key == "event":
            event = value
        elif key == "id":
            event_id = value
        elif key == "data":
            data_lines.append(value)
    return {"id": event_id, "event": event, "data": "\n".join(data_lines)}


def test_aiba_sse_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.api.sse")
    except ImportError:
        pytest.skip("aiba.api.sse is not installed in this environment")
    assert mod is not None


def test_roundtrip_single_line_event() -> None:
    frame = _format_sse('{"step":1}', event="step.done", event_id="evt-1")
    assert frame.endswith("\n\n")
    assert _parse_sse(frame) == {"id": "evt-1", "event": "step.done", "data": '{"step":1}'}


def test_roundtrip_multiline_data_preserves_newlines() -> None:
    raw = "line1\nline2\nline3"
    frame = _format_sse(raw, event="log")
    assert frame.count("data: ") == 3
    assert _parse_sse(frame)["data"] == raw


def test_heartbeat_comment_lines_are_ignored() -> None:
    frame = ": keep-alive\nevent: ping\ndata: ok\n\n"
    assert _parse_sse(frame) == {"id": "", "event": "ping", "data": "ok"}


def test_empty_data_emits_single_data_field() -> None:
    frame = _format_sse("")
    assert frame == "data: \n\n"
    assert _parse_sse(frame) == {"id": "", "event": "message", "data": ""}
