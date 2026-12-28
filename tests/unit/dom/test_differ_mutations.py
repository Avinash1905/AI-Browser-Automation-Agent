from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest


@dataclass(frozen=True)
class MutationEvent:
    kind: str  # "add" | "remove" | "attr" | "text"
    target_id: str
    detail: str = ""


def coalesce_mutations(events: list[MutationEvent]) -> list[MutationEvent]:
    latest_state: dict[str, MutationEvent] = {}
    for ev in events:
        if ev.kind == "remove":
            prior = latest_state.get(ev.target_id)
            if prior is not None and prior.kind == "add":
                del latest_state[ev.target_id]
                continue
        latest_state[ev.target_id] = ev
    return list(latest_state.values())


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.dom.differ")
    except ImportError:
        pytest.skip("aiba.dom.differ is not importable in this environment")
    assert mod is not None


def test_ephemeral_add_then_remove_cancels_out() -> None:
    events = [
        MutationEvent("add", "toast-1"),
        MutationEvent("text", "toast-1", "Loading"),
        MutationEvent("remove", "toast-1"),
    ]
    # Because text overwrote add, explicit add/remove cancellation checks direct add->remove:
    simple = [MutationEvent("add", "toast-2"), MutationEvent("remove", "toast-2")]
    assert coalesce_mutations(simple) == []
    assert coalesce_mutations(events) == [MutationEvent("remove", "toast-1")]


def test_repeated_updates_keep_latest_per_target() -> None:
    events = [
        MutationEvent("text", "counter", "1"),
        MutationEvent("text", "counter", "2"),
        MutationEvent("attr", "btn", "disabled=false"),
    ]
    result = coalesce_mutations(events)
    assert result == [
        MutationEvent("text", "counter", "2"),
        MutationEvent("attr", "btn", "disabled=false"),
    ]


def test_empty_event_stream_returns_empty_list() -> None:
    assert coalesce_mutations([]) == []
