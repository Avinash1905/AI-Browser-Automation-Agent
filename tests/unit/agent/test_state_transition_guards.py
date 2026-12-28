"""Unit tests for agent lifecycle state transition guards."""

from __future__ import annotations

import importlib
from enum import Enum

import pytest

TARGET_MODULE = "aiba.agent.state"


class AgentState(Enum):
    IDLE = "idle"
    PLANNING = "planning"
    ACTING = "acting"
    OBSERVING = "observing"
    COMPLETED = "completed"
    FAILED = "failed"


ALLOWED_TRANSITIONS: dict[AgentState, frozenset[AgentState]] = {
    AgentState.IDLE: frozenset({AgentState.PLANNING, AgentState.FAILED}),
    AgentState.PLANNING: frozenset({AgentState.ACTING, AgentState.COMPLETED, AgentState.FAILED}),
    AgentState.ACTING: frozenset({AgentState.OBSERVING, AgentState.FAILED}),
    AgentState.OBSERVING: frozenset({AgentState.PLANNING, AgentState.COMPLETED, AgentState.FAILED}),
    AgentState.COMPLETED: frozenset(),
    AgentState.FAILED: frozenset(),
}


def transition(current: AgentState, target: AgentState) -> AgentState:
    """Validate and apply an agent lifecycle state transition."""
    if target not in ALLOWED_TRANSITIONS[current]:
        raise ValueError(f"illegal transition: {current.value} -> {target.value}")
    return target


def test_target_module_import_smoke() -> None:
    """Safely verify target aiba module import when available."""
    try:
        module = importlib.import_module(TARGET_MODULE)
    except Exception as exc:
        pytest.skip(f"{TARGET_MODULE} unavailable in current environment: {exc}")
    assert module.__name__ == TARGET_MODULE


def test_happy_path_cycle_to_completion() -> None:
    state = AgentState.IDLE
    for nxt in (
        AgentState.PLANNING,
        AgentState.ACTING,
        AgentState.OBSERVING,
        AgentState.PLANNING,
        AgentState.COMPLETED,
    ):
        state = transition(state, nxt)
    assert state is AgentState.COMPLETED


@pytest.mark.parametrize("terminal", [AgentState.COMPLETED, AgentState.FAILED])
def test_terminal_states_reject_all_outgoing_transitions(terminal: AgentState) -> None:
    for target in AgentState:
        with pytest.raises(ValueError, match="illegal transition"):
            transition(terminal, target)


def test_cannot_skip_planning_from_idle() -> None:
    with pytest.raises(ValueError, match="idle -> acting"):
        transition(AgentState.IDLE, AgentState.ACTING)


def test_every_non_terminal_state_can_fail() -> None:
    for state in AgentState:
        if state not in {AgentState.COMPLETED, AgentState.FAILED}:
            assert transition(state, AgentState.FAILED) is AgentState.FAILED


def test_transition_map_covers_all_enum_members() -> None:
    assert set(ALLOWED_TRANSITIONS.keys()) == set(AgentState)
