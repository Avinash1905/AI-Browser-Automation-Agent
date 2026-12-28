"""Priority job queue, dead-letter tracking, and threaded worker pool."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import heapq
import threading
import time
from typing import Any, Callable
import uuid


class JobStatus(str, Enum):
    """Lifecycle status of a queued workflow job."""

    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    RETRYING = "retrying"
    DEAD_LETTER = "dead_letter"


@dataclass(slots=True)
class JobRecord:
    """Mutable tracking entry for one submitted automation job."""

    job_id: str
    task_name: str
    payload: dict[str, Any]
    priority: int = 0
    max_retries: int = 2
    status: JobStatus = JobStatus.QUEUED
    attempts: int = 0
    created_at: float = field(default_factory=time.time)
    finished_at: float | None = None
    result: Any = None
    last_error: str | None = None


class JobQueue:
    """Thread-safe priority queue with automatic retry and dead-letter routing."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._not_empty = threading.Condition(self._lock)
        self._heap: list[tuple[int, int, str]] = []
        self._seq = 0
        self._jobs: dict[str, JobRecord] = {}
        self._dead_letters: list[str] = []

    def enqueue(
        self,
        task_name: str,
        payload: dict[str, Any] | None = None,
        *,
        priority: int = 0,
        max_retries: int = 2,
        job_id: str | None = None,
    ) -> JobRecord:
        """Add a job to the queue; lower numeric ``priority`` runs first."""
        if max_retries < 0:
            raise ValueError("max_retries must be non-negative")
        jid = job_id or uuid.uuid4().hex
        record = JobRecord(
            job_id=jid,
            task_name=task_name,
            payload=dict(payload) if payload else {},
            priority=priority,
            max_retries=max_retries,
        )
        with self._not_empty:
            if jid in self._jobs:
                raise ValueError(f"Job ID already exists: {jid}")
            self._jobs[jid] = record
            self._seq += 1
            heapq.heappush(self._heap, (priority, self._seq, jid))
            self._not_empty.notify()
        return record

    def dequeue(self, timeout_s: float | None = 0.2) -> JobRecord | None:
        """Pop the highest-priority pending job, or return ``None`` on timeout."""
        deadline = None if timeout_s is None else time.monotonic() + timeout_s
        with self._not_empty:
            while not self._heap:
                if deadline is not None:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        return None
                    self._not_empty.wait(timeout=remaining)
                else:
                    self._not_empty.wait()
            _, _, jid = heapq.heappop(self._heap)
            job = self._jobs[jid]
            job.status = JobStatus.RUNNING
            job.attempts += 1
            return job

    def mark_succeeded(self, job_id: str, result: Any = None) -> None:
        """Mark a running job completed successfully."""
        with self._lock:
            job = self._jobs[job_id]
            job.status = JobStatus.SUCCEEDED
            job.result = result
            job.last_error = None
            job.finished_at = time.time()

    def mark_failed(self, job_id: str, error: str) -> JobStatus:
        """Re-enqueue a failed job if retries remain, else route to dead letters."""
        with self._not_empty:
            job = self._jobs[job_id]
            job.last_error = error
            if job.attempts <= job.max_retries:
                job.status = JobStatus.RETRYING
                self._seq += 1
                heapq.heappush(self._heap, (job.priority, self._seq, job_id))
                self._not_empty.notify()
                return JobStatus.RETRYING
            job.status = JobStatus.DEAD_LETTER
            job.finished_at = time.time()
            self._dead_letters.append(job_id)
            return JobStatus.DEAD_LETTER

    def get(self, job_id: str) -> JobRecord | None:
        """Look up a job record by ID."""
        with self._lock:
            return self._jobs.get(job_id)

    def pending_count(self) -> int:
        """Number of jobs waiting to be picked up by a worker."""
        with self._lock:
            return len(self._heap)

    def dead_letters(self) -> list[JobRecord]:
        """Return copies of job records that exhausted retries."""
        with self._lock:
            return [self._jobs[jid] for jid in self._dead_letters]

    def stats(self) -> dict[str, int]:
        """Count tracked jobs grouped by :class:`JobStatus`."""
        counts = {s.value: 0 for s in JobStatus}
        with self._lock:
            for job in self._jobs.values():
                counts[job.status.value] += 1
        return counts


JobHandler = Callable[[dict[str, Any]], Any]


class WorkerPool:
    """Managed pool of daemon worker threads draining a :class:`JobQueue`."""

    def __init__(
        self,
        queue: JobQueue,
        handlers: dict[str, JobHandler],
        *,
        num_workers: int = 2,
        poll_timeout_s: float = 0.05,
    ) -> None:
        if num_workers < 1:
            raise ValueError("num_workers must be >= 1")
        self.queue = queue
        self.handlers = dict(handlers)
        self.num_workers = num_workers
        self.poll_timeout_s = poll_timeout_s
        self._stop_event = threading.Event()
        self._threads: list[threading.Thread] = []
        self._active_lock = threading.Lock()
        self._active = 0

    def register_handler(self, task_name: str, handler: JobHandler) -> None:
        """Register or replace a task handler before starting workers."""
        self.handlers[task_name] = handler

    def _worker_loop(self) -> None:
        while not self._stop_event.is_set():
            job = self.queue.dequeue(timeout_s=self.poll_timeout_s)
            if job is None:
                continue
            with self._active_lock:
                self._active += 1
            try:
                handler = self.handlers.get(job.task_name)
                if handler is None:
                    raise KeyError(f"No handler registered for task '{job.task_name}'")
                result = handler(job.payload)
                self.queue.mark_succeeded(job.job_id, result=result)
            except Exception as exc:  # noqa: BLE001
                self.queue.mark_failed(job.job_id, f"{type(exc).__name__}: {exc}")
            finally:
                with self._active_lock:
                    self._active -= 1

    def start(self) -> None:
        """Launch all background worker threads."""
        if self._threads:
            return
        self._stop_event.clear()
        for idx in range(self.num_workers):
            thread = threading.Thread(
                target=self._worker_loop,
                name=f"aiba-worker-{idx}",
                daemon=True,
            )
            self._threads.append(thread)
            thread.start()

    def drain(self, timeout_s: float = 5.0) -> bool:
        """Wait until both the pending queue and active jobs reach zero."""
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            with self._active_lock:
                active = self._active
            if active == 0 and self.queue.pending_count() == 0:
                return True
            time.sleep(0.01)
        return False

    def stop(self, timeout_s: float = 2.0) -> None:
        """Signal all workers to exit and wait up to ``timeout_s``."""
        self._stop_event.set()
        deadline = time.monotonic() + timeout_s
        for thread in self._threads:
            remaining = max(0.0, deadline - time.monotonic())
            thread.join(timeout=remaining)
        self._threads.clear()
