"""Run artifact bundle storage, SHA-256 manifests, ZIP packaging, and retention."""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path
import shutil
import time
from typing import Any
import zipfile

MANIFEST_FILENAME = "manifest.json"


class ArtifactIntegrityError(ValueError):
    """Raised when an artifact fails size, path-safety, or SHA-256 checks."""


def _validate_rel_path(rel_path: str) -> str:
    """Normalize and reject absolute or parent-traversal relative paths."""
    normalized = rel_path.replace("\\", "/").strip()
    if not normalized or normalized.startswith("/"):
        raise ArtifactIntegrityError(f"Artifact path must be relative: {rel_path!r}")
    parts = [p for p in normalized.split("/") if p]
    if any(p in (".", "..") for p in parts):
        raise ArtifactIntegrityError(f"Unsafe artifact path traversal: {rel_path!r}")
    return "/".join(parts)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True, slots=True)
class ArtifactEntry:
    """Metadata record for a single file stored inside a run artifact bundle."""

    rel_path: str
    size_bytes: int
    sha256: str
    content_type: str = "application/octet-stream"
    created_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        """Serialize entry metadata to a plain dictionary."""
        return {
            "rel_path": self.rel_path,
            "size_bytes": self.size_bytes,
            "sha256": self.sha256,
            "content_type": self.content_type,
            "created_at": self.created_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ArtifactEntry:
        """Deserialize an :class:`ArtifactEntry` from a dictionary."""
        return cls(
            rel_path=_validate_rel_path(str(data["rel_path"])),
            size_bytes=int(data["size_bytes"]),
            sha256=str(data["sha256"]),
            content_type=str(data.get("content_type", "application/octet-stream")),
            created_at=float(data.get("created_at", time.time())),
        )


@dataclass(slots=True)
class BundleManifest:
    """Top-level manifest describing every artifact belonging to one run."""

    run_id: str
    workflow_name: str
    created_at: float = field(default_factory=time.time)
    metadata: dict[str, Any] = field(default_factory=dict)
    entries: dict[str, ArtifactEntry] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialize the manifest to a JSON-compatible dictionary."""
        return {
            "run_id": self.run_id,
            "workflow_name": self.workflow_name,
            "created_at": self.created_at,
            "metadata": dict(self.metadata),
            "entries": {k: v.to_dict() for k, v in sorted(self.entries.items())},
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> BundleManifest:
        """Deserialize a manifest dictionary."""
        raw_entries = data.get("entries", {})
        return cls(
            run_id=str(data["run_id"]),
            workflow_name=str(data.get("workflow_name", "")),
            created_at=float(data.get("created_at", time.time())),
            metadata=dict(data.get("metadata", {})),
            entries={k: ArtifactEntry.from_dict(v) for k, v in raw_entries.items()},
        )


class ArtifactBundle:
    """Directory-backed artifact store for a single automation workflow run."""

    def __init__(self, directory: Path, manifest: BundleManifest) -> None:
        self.directory = Path(directory)
        self.manifest = manifest
        self.directory.mkdir(parents=True, exist_ok=True)
        self._save_manifest()

    def _save_manifest(self) -> None:
        manifest_path = self.directory / MANIFEST_FILENAME
        manifest_path.write_text(
            json.dumps(self.manifest.to_dict(), indent=2, sort_keys=True),
            encoding="utf-8",
        )

    def add_bytes(
        self,
        rel_path: str,
        content: bytes,
        *,
        content_type: str = "application/octet-stream",
    ) -> ArtifactEntry:
        """Write raw bytes into the bundle and update its manifest."""
        safe = _validate_rel_path(rel_path)
        target = self.directory / safe
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        entry = ArtifactEntry(
            rel_path=safe,
            size_bytes=len(content),
            sha256=_sha256_bytes(content),
            content_type=content_type,
        )
        self.manifest.entries[safe] = entry
        self._save_manifest()
        return entry

    def add_text(
        self,
        rel_path: str,
        text: str,
        *,
        content_type: str = "text/plain; charset=utf-8",
    ) -> ArtifactEntry:
        """Write UTF-8 text into the bundle."""
        return self.add_bytes(rel_path, text.encode("utf-8"), content_type=content_type)

    def add_json(self, rel_path: str, payload: Any) -> ArtifactEntry:
        """Serialize ``payload`` as formatted JSON inside the bundle."""
        encoded = json.dumps(payload, indent=2, sort_keys=True)
        return self.add_text(rel_path, encoded, content_type="application/json")

    def read_bytes(self, rel_path: str, *, verify: bool = True) -> bytes:
        """Read an artifact file, optionally validating its SHA-256 digest."""
        safe = _validate_rel_path(rel_path)
        if safe not in self.manifest.entries:
            raise KeyError(f"Artifact not in manifest: {safe}")
        data = (self.directory / safe).read_bytes()
        if verify:
            expected = self.manifest.entries[safe]
            if len(data) != expected.size_bytes or _sha256_bytes(data) != expected.sha256:
                raise ArtifactIntegrityError(f"Integrity mismatch for artifact '{safe}'")
        return data

    def verify_all(self) -> list[str]:
        """Verify every artifact in the manifest and return any error messages."""
        issues: list[str] = []
        for rel, entry in self.manifest.entries.items():
            path = self.directory / rel
            if not path.is_file():
                issues.append(f"Missing artifact file: {rel}")
                continue
            data = path.read_bytes()
            if len(data) != entry.size_bytes:
                issues.append(f"Size mismatch for {rel}: {len(data)} != {entry.size_bytes}")
            elif _sha256_bytes(data) != entry.sha256:
                issues.append(f"SHA-256 mismatch for {rel}")
        return issues

    def export_zip(self, destination: Path) -> Path:
        """Archive the bundle and manifest into a compressed ZIP file."""
        dest = Path(destination)
        dest.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(dest, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.write(self.directory / MANIFEST_FILENAME, arcname=MANIFEST_FILENAME)
            for rel in sorted(self.manifest.entries):
                zf.write(self.directory / rel, arcname=rel)
        return dest


class ArtifactManager:
    """Manages multiple run bundles under a common root directory."""

    def __init__(self, root_dir: Path) -> None:
        self.root_dir = Path(root_dir)
        self.root_dir.mkdir(parents=True, exist_ok=True)

    def create_bundle(
        self,
        run_id: str,
        workflow_name: str,
        *,
        metadata: dict[str, Any] | None = None,
    ) -> ArtifactBundle:
        """Initialize a new run artifact bundle directory."""
        safe_id = _validate_rel_path(run_id)
        if "/" in safe_id:
            raise ArtifactIntegrityError(f"run_id must be a single path segment: {run_id!r}")
        manifest = BundleManifest(
            run_id=safe_id,
            workflow_name=workflow_name,
            metadata=dict(metadata) if metadata else {},
        )
        return ArtifactBundle(self.root_dir / safe_id, manifest)

    def load_bundle(self, run_id: str) -> ArtifactBundle:
        """Load an existing bundle and its manifest from disk."""
        bundle_dir = self.root_dir / _validate_rel_path(run_id)
        manifest_path = bundle_dir / MANIFEST_FILENAME
        if not manifest_path.is_file():
            raise FileNotFoundError(f"Bundle manifest not found for run '{run_id}'")
        manifest = BundleManifest.from_dict(json.loads(manifest_path.read_text(encoding="utf-8")))
        return ArtifactBundle(bundle_dir, manifest)

    def prune_older_than(self, max_age_s: float, *, now: float | None = None) -> list[str]:
        """Delete bundles whose manifest timestamp exceeds ``max_age_s``."""
        cutoff = (time.time() if now is None else now) - max_age_s
        removed: list[str] = []
        for child in sorted(self.root_dir.iterdir()):
            if not child.is_dir():
                continue
            manifest_path = child / MANIFEST_FILENAME
            if not manifest_path.is_file():
                continue
            manifest = BundleManifest.from_dict(
                json.loads(manifest_path.read_text(encoding="utf-8"))
            )
            if manifest.created_at < cutoff:
                shutil.rmtree(child)
                removed.append(manifest.run_id)
        return removed
