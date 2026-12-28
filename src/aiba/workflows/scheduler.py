"""Pure-stdlib 5-field cron parser, scheduler, and SLA breach watcher."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Callable


def _parse_cron_field(expr: str, minimum: int, maximum: int) -> frozenset[int]:
    """Parse one 5-field cron component into a concrete set of integers."""
    values: set[int] = set()
    for part in expr.split(","):
        token = part.strip()
        if not token:
            raise ValueError(f"Empty cron token in field '{expr}'")
        if "/" in token:
            base, step_raw = token.split("/", 1)
            step = int(step_raw)
            if step <= 0:
                raise ValueError(f"Cron step must be positive: '{token}'")
        else:
            base = token
            step = 1

        if base == "*":
            start, end = minimum, maximum
        elif "-" in base:
            lo_raw, hi_raw = base.split("-", 1)
            start, end = int(lo_raw), int(hi_raw)
        else:
            start = end = int(base)

        if start < minimum or end > maximum or start > end:
            raise ValueError(
                f"Cron value '{token}' out of bounds [{minimum}, {maximum}]"
            )
        values.update(range(start, end + 1, step))

    if not values:
        raise ValueError(f"Cron field '{expr}' matched no values")
    return frozenset(values)


@dataclass(frozen=True, slots=True)
class CronExpression:
    """Parsed 5-field cron schedule (minute, hour, day, month, weekday)."""

    raw: str
    minutes: frozenset[int]
    hours: frozenset[int]
    days: frozenset[int]
    months: frozenset[int]
    weekdays: frozenset[int]

    @classmethod
    def parse(cls, expression: str) -> CronExpression:
        """Parse a standard 5-field cron string (weekday 0=Sunday..6=Saturday)."""
        parts = expression.strip().split()
        if len(parts) != 5:
            raise ValueError(f"Expected 5 cron fields, got {len(parts)}: {expression!r}")
        return cls(
            raw=expression.strip(),
            minutes=_parse_cron_field(parts[0], 0, 59),
            hours=_parse_cron_field(parts[1], 0, 23),
            days=_parse_cron_field(parts[2], 1, 31),
            months=_parse_cron_field(parts[3], 1, 12),
            weekdays=_parse_cron_field(parts[4], 0, 6),
        )

    def matches(self, dt: datetime) -> bool:
        """Return ``True`` if ``dt`` satisfies all five cron fields."""
        cron_weekday = (dt.weekday() + 1) % 7  # Python Monday=0 -> Cron Sunday=0
        return (
            dt.minute in self.minutes
            and dt.hour in self.hours
            and dt.day in self.days
            and dt.month in self.months
            and cron_weekday in self.weekdays
        )

    def next_run(self, after: datetime, max_lookahead_days: int = 366) -> datetime | None:
        """Compute the next minute-aligned run time strictly after ``after``."""
        candidate = after.replace(second=0, microsecond=0) + timedelta(minutes=1)
        limit = candidate + timedelta(days=max_lookahead_days)
        while candidate <= limit:
            if candidate.month not in self.months:
                next_month = (candidate.month % 12) + 1
                year = candidate.year + (1 if next_month == 1 else 0)
                candidate = candidate.replace(
                    year=year, month=next_month, day=1, hour=0, minute=0
                )
                continue
            cron_weekday = (candidate.weekday() + 1) % 7
            if candidate.day not in self.days or cron_weekday not in self.weekdays:
                candidate = (candidate + timedelta(days=1)).replace(hour=0, minute=0)
                continue
            if candidate.hour not in self.hours:
                candidate = (candidate + timedelta(hours=1)).replace(minute=0)
                continue
            if candidate.minute not in self.minutes:
                candidate += timedelta(minutes=1)
                continue
            return candidate
        return None


@dataclass(frozen=True, slots=True)
class SlaBreach:
    """Alert emitted when a scheduled job misses its runtime or freshness SLA."""

    job_name: str
    reason: str
    observed_s: float
    threshold_s: float
    detected_at: datetime


@dataclass(slots=True)
class ScheduledJob:
    """Recurring workflow schedule paired with SLA thresholds."""

    name: str
    cron: CronExpression
    callback: Callable[[], None]
    max_duration_s: float = 300.0
    max_staleness_s: float | None = None
    enabled: bool = True
    last_run_at: datetime | None = None
    last_duration_s: float | None = None
    last_error: str | None = None


class SlaWatcher:
    """Evaluates job duration and freshness budgets to detect SLA breaches."""

    def __init__(self) -> None:
        self.breaches: list[SlaBreach] = []

    def check_job(self, job: ScheduledJob, now: datetime) -> list[SlaBreach]:
        """Inspect ``job`` metrics against configured SLA thresholds."""
        found: list[SlaBreach] = []
        if job.last_duration_s is not None and job.last_duration_s > job.max_duration_s:
            found.append(
                SlaBreach(
                    job_name=job.name,
                    reason="duration_exceeded",
                    observed_s=job.last_duration_s,
                    threshold_s=job.max_duration_s,
                    detected_at=now,
                )
            )
        if job.max_staleness_s is not None and job.last_run_at is not None:
            age = (now - job.last_run_at).total_seconds()
            if age > job.max_staleness_s:
                found.append(
                    SlaBreach(
                        job_name=job.name,
                        reason="staleness_exceeded",
                        observed_s=age,
                        threshold_s=job.max_staleness_s,
                        detected_at=now,
                    )
                )
        self.breaches.extend(found)
        return found


@dataclass(slots=True)
class CronScheduler:
    """Deterministic tick-driven scheduler for recurring automation jobs."""

    jobs: dict[str, ScheduledJob] = field(default_factory=dict)
    sla_watcher: SlaWatcher = field(default_factory=SlaWatcher)

    def register(
        self,
        name: str,
        cron_expr: str,
        callback: Callable[[], None],
        *,
        max_duration_s: float = 300.0,
        max_staleness_s: float | None = None,
    ) -> ScheduledJob:
        """Register a cron-triggered job."""
        if name in self.jobs:
            raise ValueError(f"Scheduled job already exists: {name}")
        job = ScheduledJob(
            name=name,
            cron=CronExpression.parse(cron_expr),
            callback=callback,
            max_duration_s=max_duration_s,
            max_staleness_s=max_staleness_s,
        )
        self.jobs[name] = job
        return job

    def due_jobs(self, now: datetime) -> list[ScheduledJob]:
        """Return enabled jobs matching ``now`` that have not yet fired this minute."""
        minute_key = now.replace(second=0, microsecond=0)
        due: list[ScheduledJob] = []
        for job in self.jobs.values():
            if not job.enabled or not job.cron.matches(minute_key):
                continue
            if job.last_run_at is not None:
                prev_min = job.last_run_at.replace(second=0, microsecond=0)
                if prev_min == minute_key:
                    continue
            due.append(job)
        return due

    def tick(self, now: datetime | None = None) -> tuple[list[str], list[SlaBreach]]:
        """Run all due jobs at ``now`` and evaluate SLA watches."""
        ts = now or datetime.now(timezone.utc)
        executed: list[str] = []
        breaches: list[SlaBreach] = []

        for job in self.due_jobs(ts):
            started = datetime.now(timezone.utc)
            try:
                job.callback()
                job.last_error = None
            except Exception as exc:  # noqa: BLE001
                job.last_error = f"{type(exc).__name__}: {exc}"
            elapsed = (datetime.now(timezone.utc) - started).total_seconds()
            job.last_run_at = ts
            job.last_duration_s = elapsed
            executed.append(job.name)

        for job in self.jobs.values():
            if job.enabled:
                breaches.extend(self.sla_watcher.check_job(job, ts))
        return executed, breaches
