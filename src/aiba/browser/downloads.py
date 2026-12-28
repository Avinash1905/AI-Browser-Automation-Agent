"""Download lifecycle tracker and file integrity verifier."""

from __future__ import annotations

import enum
import hashlib
import re
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from aiba.browser.base import BrowserError

_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


class DownloadState(str, enum.Enum):
    """Lifecycle states of a tracked browser download."""

    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class DownloadVerificationError(BrowserError):
    """Raised when a downloaded file fails integrity or policy verification."""

    def __init__(self, message: str, *, download_id: str = "") -> None:
        super().__init__(
            message,
            code="DOWNLOAD_VERIFICATION_FAILED",
            details={"download_id": download_id},
        )


def sanitize_filename(filename: str, *, fallback: str = "download.bin") -> str:
    """Strip directory traversal components and unsafe characters from a filename."""
    base = Path(filename.replace("\\", "/")).name.strip()
    if not base or base in {".", ".."}:
        return fallback
    cleaned = _SAFE_NAME_RE.sub("_", base).strip("._")
    return cleaned or fallback


def compute_sha256(path: str | Path, *, chunk_size: int = 65_536) -> str:
    """Stream-compute the lowercase hex SHA-256 digest of a file."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        while chunk := handle.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


@dataclass(slots=True)
class DownloadPolicy:
    """Security and integrity policy applied to completed downloads."""

    allowed_extensions: frozenset[str] | None = None
    max_bytes: int | None = None
    min_bytes: int = 1
    expected_sha256: str | None = None


@dataclass(slots=True)
class DownloadRecord:
    """Tracks state and verification metadata for a single download."""

    download_id: str
    url: str
    suggested_filename: str
    target_path: Path
    state: DownloadState = DownloadState.PENDING
    received_bytes: int = 0
    total_bytes: int | None = None
    sha256: str | None = None
    error: str | None = None
    started_at: float = field(default_factory=time.time)
    completed_at: float | None = None

    @property
    def progress_ratio(self) -> float | None:
        if self.total_bytes is None or self.total_bytes <= 0:
            return None
        return min(1.0, self.received_bytes / self.total_bytes)

    @property
    def duration_seconds(self) -> float:
        end = self.completed_at if self.completed_at is not None else time.time()
        return max(0.0, end - self.started_at)

    def to_dict(self) -> dict[str, Any]:
        return {
            "download_id": self.download_id,
            "url": self.url,
            "suggested_filename": self.suggested_filename,
            "target_path": str(self.target_path),
            "state": self.state.value,
            "received_bytes": self.received_bytes,
            "total_bytes": self.total_bytes,
            "sha256": self.sha256,
            "error": self.error,
            "duration_seconds": round(self.duration_seconds, 4),
        }


class FileVerifier:
    """Verifies downloaded files against size, extension, and SHA-256 rules."""

    @staticmethod
    def verify(record: DownloadRecord, policy: DownloadPolicy | None = None) -> str:
        rules = policy or DownloadPolicy()
        path = record.target_path
        if not path.exists() or not path.is_file():
            raise DownloadVerificationError(
                f"Downloaded file does not exist: {path}",
                download_id=record.download_id,
            )

        if rules.allowed_extensions is not None:
            normalized = {ext.lower() if ext.startswith(".") else f".{ext.lower()}" for ext in rules.allowed_extensions}
            if path.suffix.lower() not in normalized:
                raise DownloadVerificationError(
                    f"Extension '{path.suffix}' is not in allowed set {sorted(normalized)}",
                    download_id=record.download_id,
                )

        size = path.stat().st_size
        if size < rules.min_bytes:
            raise DownloadVerificationError(
                f"File size {size} bytes is below minimum {rules.min_bytes} bytes.",
                download_id=record.download_id,
            )
        if rules.max_bytes is not None and size > rules.max_bytes:
            raise DownloadVerificationError(
                f"File size {size} bytes exceeds maximum {rules.max_bytes} bytes.",
                download_id=record.download_id,
            )

        digest = compute_sha256(path)
        if rules.expected_sha256 is not None and digest != rules.expected_sha256.lower():
            raise DownloadVerificationError(
                f"SHA-256 mismatch: expected {rules.expected_sha256.lower()}, got {digest}",
                download_id=record.download_id,
            )
        record.sha256 = digest
        record.received_bytes = size
        return digest


class DownloadTracker:
    """Registers browser downloads, updates progress, and runs verification."""

    def __init__(self, download_dir: str | Path, *, default_policy: DownloadPolicy | None = None) -> None:
        self.download_dir = Path(download_dir).resolve()
        self.default_policy = default_policy or DownloadPolicy()
        self._records: dict[str, DownloadRecord] = {}

    def _resolve_target(self, filename: str) -> Path:
        safe_name = sanitize_filename(filename)
        candidate = (self.download_dir / safe_name).resolve()
        if self.download_dir not in candidate.parents and candidate != self.download_dir:
            raise DownloadVerificationError("Resolved download path escapes download_dir.")
        return candidate

    def start(
        self,
        url: str,
        suggested_filename: str,
        *,
        total_bytes: int | None = None,
        download_id: str | None = None,
    ) -> DownloadRecord:
        self.download_dir.mkdir(parents=True, exist_ok=True)
        did = download_id or f"dl_{uuid.uuid4().hex[:10]}"
        target = self._resolve_target(suggested_filename)
        record = DownloadRecord(
            download_id=did,
            url=url,
            suggested_filename=suggested_filename,
            target_path=target,
            state=DownloadState.IN_PROGRESS,
            total_bytes=total_bytes,
        )
        self._records[did] = record
        return record

    def get(self, download_id: str) -> DownloadRecord:
        if download_id not in self._records:
            raise BrowserError(f"Unknown download id: {download_id}", code="DOWNLOAD_NOT_FOUND")
        return self._records[download_id]

    def update_progress(self, download_id: str, received_bytes: int, *, total_bytes: int | None = None) -> DownloadRecord:
        record = self.get(download_id)
        record.received_bytes = max(0, received_bytes)
        if total_bytes is not None:
            record.total_bytes = total_bytes
        record.state = DownloadState.IN_PROGRESS
        return record

    def complete(self, download_id: str, *, policy: DownloadPolicy | None = None, verify: bool = True) -> DownloadRecord:
        record = self.get(download_id)
        record.completed_at = time.time()
        if verify:
            try:
                FileVerifier.verify(record, policy or self.default_policy)
            except DownloadVerificationError as exc:
                record.state = DownloadState.FAILED
                record.error = str(exc)
                raise
        record.state = DownloadState.COMPLETED
        return record

    def fail(self, download_id: str, error: str) -> DownloadRecord:
        record = self.get(download_id)
        record.state = DownloadState.FAILED
        record.error = error
        record.completed_at = time.time()
        return record

    def cancel(self, download_id: str) -> DownloadRecord:
        record = self.get(download_id)
        record.state = DownloadState.CANCELLED
        record.completed_at = time.time()
        return record

    def list_records(self, *, state: DownloadState | None = None) -> list[DownloadRecord]:
        records = list(self._records.values())
        if state is not None:
            records = [r for r in records if r.state == state]
        return records

    def cleanup_failed(self, *, unlink_files: bool = True) -> int:
        removed = 0
        for did in [k for k, v in self._records.items() if v.state == DownloadState.FAILED]:
            record = self._records.pop(did)
            if unlink_files and record.target_path.exists():
                record.target_path.unlink(missing_ok=True)
            removed += 1
        return removed
