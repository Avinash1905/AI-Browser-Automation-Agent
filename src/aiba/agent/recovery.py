"""Loop detection and escalating stall recovery for browser agent runs."""

from __future__ import annotations

import hashlib
import json
from collections import deque
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class StallKind(str, Enum):
    """Category of detected repetition or lack of progress."""

    NONE = "none"
    EXACT_REPEAT = "exact_repeat"
    ALTERNATING_CYCLE = "alternating_cycle"
    NO_PROGRESS_URL = "no_progress_url"
    ERROR_STREAK = "error_streak"


class RecoveryStrategy(str, Enum):
    """Remediation strategy emitted when a stall is detected."""

    CONTINUE = "continue"
    REFRESH_OBSERVATION = "refresh_observation"
    SCROLL_OR_EXPLORE = "scroll_or_explore"
    REPLAN = "replan"
    GO_BACK = "go_back"
    ABORT = "abort"


@dataclass(frozen=True, slots=True)
class ActionSignature:
    """Compact fingerprint of a single step for repetition comparisons."""

    action: str
    args_hash: str
    url: str
    state_hash: str
    success: bool

    @classmethod
    def from_step(
        cls,
        action: str,
        arguments: dict[str, Any],
        url: str,
        *,
        dom_text: str = "",
        success: bool = True,
    ) -> ActionSignature:
        """Build a deterministic fingerprint from step parameters."""
        args_blob = json.dumps(arguments, sort_keys=True, default=str)
        args_hash = hashlib.sha256(args_blob.encode("utf-8")).hexdigest()[:12]
        state_hash = hashlib.sha256(f"{url}|{dom_text[:500]}".encode("utf-8")).hexdigest()[:12]
        return cls(
            action=action.strip().lower(),
            args_hash=args_hash,
            url=url,
            state_hash=state_hash,
            success=success,
        )

    @property
    def action_key(self) -> tuple[str, str]:
        """Tuple identifying the action and normalized arguments."""
        return (self.action, self.args_hash)


@dataclass(frozen=True, slots=True)
class StallDiagnosis:
    """Result returned by :class:`LoopDetector.diagnose`."""

    kind: StallKind
    severity: int
    evidence: str
    window_size: int

    @property
    def is_stalled(self) -> bool:
        """Return whether a stall condition was detected."""
        return self.kind != StallKind.NONE


@dataclass(frozen=True, slots=True)
class RecoveryPlan:
    """Actionable recovery directive produced by :class:`StallRecoveryManager`."""

    strategy: RecoveryStrategy
    reason: str
    attempt: int
    max_attempts: int
    metadata: dict[str, Any] = field(default_factory=dict)


class LoopDetector:
    """Inspects a sliding window of :class:`ActionSignature` items for loops/stalls."""

    def __init__(
        self,
        *,
        window_size: int = 10,
        repeat_threshold: int = 3,
        url_stall_threshold: int = 4,
        error_streak_threshold: int = 3,
    ) -> None:
        self.window_size = max(4, window_size)
        self.repeat_threshold = max(2, repeat_threshold)
        self.url_stall_threshold = max(2, url_stall_threshold)
        self.error_streak_threshold = max(2, error_streak_threshold)
        self._window: deque[ActionSignature] = deque(maxlen=self.window_size)

    def record(self, signature: ActionSignature) -> StallDiagnosis:
        """Append ``signature`` and evaluate current stall state."""
        self._window.append(signature)
        return self.diagnose()

    def reset(self) -> None:
        """Clear recorded step signatures."""
        self._window.clear()

    def diagnose(self) -> StallDiagnosis:
        """Analyze recorded signatures in priority order."""
        items = list(self._window)
        count = len(items)
        if count == 0:
            return StallDiagnosis(StallKind.NONE, 0, "no steps recorded", 0)

        # 1. Consecutive error streak
        if count >= self.error_streak_threshold:
            tail = items[-self.error_streak_threshold :]
            if all(not s.success for s in tail):
                return StallDiagnosis(
                    StallKind.ERROR_STREAK,
                    severity=3,
                    evidence=f"{self.error_streak_threshold} consecutive failed actions",
                    window_size=count,
                )

        # 2. Exact repeat of same action + arguments
        if count >= self.repeat_threshold:
            tail = items[-self.repeat_threshold :]
            first_key = tail[0].action_key
            if all(s.action_key == first_key for s in tail):
                return StallDiagnosis(
                    StallKind.EXACT_REPEAT,
                    severity=3,
                    evidence=f"Action {tail[0].action!r} repeated {self.repeat_threshold} times",
                    window_size=count,
                )

        # 3. Alternating A -> B -> A -> B cycle
        if count >= 4:
            a1, b1, a2, b2 = items[-4:]
            if a1.action_key == a2.action_key and b1.action_key == b2.action_key:
                if a1.action_key != b1.action_key:
                    return StallDiagnosis(
                        StallKind.ALTERNATING_CYCLE,
                        severity=2,
                        evidence=f"Alternating cycle detected: {a1.action!r} <-> {b1.action!r}",
                        window_size=count,
                    )

        # 4. Unchanged URL and state hash across multiple actions
        if count >= self.url_stall_threshold:
            tail = items[-self.url_stall_threshold :]
            state = tail[0].state_hash
            if all(s.state_hash == state for s in tail):
                return StallDiagnosis(
                    StallKind.NO_PROGRESS_URL,
                    severity=1,
                    evidence=f"No state change on {tail[0].url} for {self.url_stall_threshold} steps",
                    window_size=count,
                )

        return StallDiagnosis(StallKind.NONE, 0, "making progress", count)


class StallRecoveryManager:
    """Escalates recovery strategies across repeated stalls before aborting."""

    DEFAULT_ESCALATION: tuple[RecoveryStrategy, ...] = (
        RecoveryStrategy.REFRESH_OBSERVATION,
        RecoveryStrategy.SCROLL_OR_EXPLORE,
        RecoveryStrategy.REPLAN,
        RecoveryStrategy.GO_BACK,
        RecoveryStrategy.ABORT,
    )

    def __init__(
        self,
        max_recoveries: int = 4,
        escalation: tuple[RecoveryStrategy, ...] = DEFAULT_ESCALATION,
    ) -> None:
        self.max_recoveries = max(1, max_recoveries)
        self.escalation = escalation
        self._attempts: int = 0
        self._history: list[RecoveryPlan] = []

    @property
    def attempts(self) -> int:
        """Total recovery attempts issued so far."""
        return self._attempts

    def reset(self) -> None:
        """Reset recovery escalation counter after meaningful progress."""
        self._attempts = 0

    def plan_recovery(self, diagnosis: StallDiagnosis) -> RecoveryPlan:
        """Choose the next recovery strategy for ``diagnosis``."""
        if not diagnosis.is_stalled:
            return RecoveryPlan(
                strategy=RecoveryStrategy.CONTINUE,
                reason=diagnosis.evidence,
                attempt=self._attempts,
                max_attempts=self.max_recoveries,
            )

        self._attempts += 1
        if self._attempts > self.max_recoveries:
            plan = RecoveryPlan(
                strategy=RecoveryStrategy.ABORT,
                reason=f"Recovery budget exhausted ({self.max_recoveries}): {diagnosis.evidence}",
                attempt=self._attempts,
                max_attempts=self.max_recoveries,
                metadata={"stall_kind": diagnosis.kind.value},
            )
            self._history.append(plan)
            return plan

        if diagnosis.kind == StallKind.ERROR_STREAK:
            strategy = RecoveryStrategy.REPLAN if self._attempts <= 2 else RecoveryStrategy.ABORT
        else:
            index = min(self._attempts - 1, len(self.escalation) - 1)
            strategy = self.escalation[index]

        plan = RecoveryPlan(
            strategy=strategy,
            reason=diagnosis.evidence,
            attempt=self._attempts,
            max_attempts=self.max_recoveries,
            metadata={"stall_kind": diagnosis.kind.value, "severity": diagnosis.severity},
        )
        self._history.append(plan)
        return plan

    @property
    def history(self) -> tuple[RecoveryPlan, ...]:
        """Return immutable history of issued recovery plans."""
        return tuple(self._history)
