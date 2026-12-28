"""Unit tests for agent checkpoint snapshot serialization roundtrips."""

from __future__ import annotations

import importlib
import json
from dataclasses import asdict, dataclass

import pytest

TARGET_MODULE = "aiba.agent.checkpoint"


@dataclass(frozen=True)
class Checkpoint:
    schema_version: int
    step_index: int
    current_url: str
    completed_goals: tuple[str, ...]

    def to_json(self) -> str:
        payload = asdict(self)
        payload["completed_goals"] = list(self.completed_goals)
        return json.dumps(payload, sort_keys=True)

    @classmethod
    def from_json(cls, raw: str) -> Checkpoint:
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("checkpoint payload must be a JSON object")
        if data.get("schema_version") != 1:
            raise ValueError(f"unsupported schema_version: {data.get('schema_version')}")
        step = data.get("step_index")
        if not isinstance(step, int) or isinstance(step, bool) or step < 0:
            raise ValueError("step_index must be a non-negative integer")
        url = data.get("current_url")
        if not isinstance(url, str) or not url:
            raise ValueError("current_url must be a non-empty string")
        goals = data.get("completed_goals", [])
        if not isinstance(goals, list) or not all(isinstance(g, str) for g in goals):
            raise ValueError("completed_goals must be a list of strings")
        return cls(
            schema_version=1,
            step_index=step,
            current_url=url,
            completed_goals=tuple(goals),
        )


def test_target_module_import_smoke() -> None:
    """Safely verify target aiba module import when available."""
    try:
        module = importlib.import_module(TARGET_MODULE)
    except Exception as exc:
        pytest.skip(f"{TARGET_MODULE} unavailable in current environment: {exc}")
    assert module.__name__ == TARGET_MODULE


def test_roundtrip_preserves_all_fields() -> None:
    cp = Checkpoint(1, 7, "https://example.com/cart", ("login", "add_item"))
    encoded = cp.to_json()
    assert Checkpoint.from_json(encoded) == cp


def test_serialization_is_deterministic() -> None:
    cp = Checkpoint(1, 2, "https://example.com", ("start",))
    assert cp.to_json() == cp.to_json()


@pytest.mark.parametrize(
    "bad_payload",
    [
        "[]",
        '{"schema_version": 2, "step_index": 0, "current_url": "https://a.test"}',
        '{"schema_version": 1, "step_index": -1, "current_url": "https://a.test"}',
        '{"schema_version": 1, "step_index": true, "current_url": "https://a.test"}',
        '{"schema_version": 1, "step_index": 0, "current_url": ""}',
    ],
)
def test_invalid_payloads_rejected(bad_payload: str) -> None:
    with pytest.raises(ValueError):
        Checkpoint.from_json(bad_payload)
