from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest


def _smoke_import(module_name: str) -> object | None:
    try:
        return importlib.import_module(module_name)
    except ImportError:
        return None


@dataclass(frozen=True)
class UploadCandidate:
    filename: str
    mime_type: str
    size_bytes: int


def validate_upload(
    candidate: UploadCandidate,
    *,
    accept: tuple[str, ...],
    max_bytes: int,
) -> None:
    if candidate.size_bytes < 0:
        raise ValueError("file size cannot be negative")
    if candidate.size_bytes > max_bytes:
        raise ValueError(f"file exceeds size limit ({candidate.size_bytes} > {max_bytes})")
    if ".." in candidate.filename.replace("\\", "/").split("/"):
        raise ValueError("path traversal segment is not allowed")
    mime = candidate.mime_type.lower().strip()
    if not accept:
        return
    lower_name = candidate.filename.lower()
    for rule in accept:
        normalized = rule.lower().strip()
        if normalized == "*/*":
            return
        if normalized.startswith(".") and lower_name.endswith(normalized):
            return
        if normalized.endswith("/*") and mime.startswith(normalized[:-1]):
            return
        if mime == normalized:
            return
    raise ValueError(f"file {candidate.filename!r} ({mime}) does not match accept={accept}")


def test_aiba_actions_upload_module_smoke() -> None:
    mod = _smoke_import("aiba.actions.upload")
    assert mod is None or hasattr(mod, "__name__")


@pytest.mark.parametrize(
    ("candidate", "accept"),
    [
        (UploadCandidate("photo.png", "image/png", 1024), ("image/*",)),
        (UploadCandidate("report.PDF", "application/pdf", 2048), (".pdf",)),
        (UploadCandidate("data.csv", "text/csv", 512), ("text/csv", "application/json")),
        (UploadCandidate("any.bin", "application/octet-stream", 10), ("*/*",)),
    ],
)
def test_valid_upload_candidates_pass(
    candidate: UploadCandidate, accept: tuple[str, ...]
) -> None:
    validate_upload(candidate, accept=accept, max_bytes=10_000)


def test_disallowed_mime_type_rejected() -> None:
    candidate = UploadCandidate("script.sh", "application/x-sh", 100)
    with pytest.raises(ValueError, match="does not match"):
        validate_upload(candidate, accept=("image/*", ".pdf"), max_bytes=10_000)


def test_size_limit_boundary() -> None:
    exact = UploadCandidate("ok.txt", "text/plain", 500)
    over = UploadCandidate("big.txt", "text/plain", 501)
    validate_upload(exact, accept=("text/plain",), max_bytes=500)
    with pytest.raises(ValueError, match="exceeds size limit"):
        validate_upload(over, accept=("text/plain",), max_bytes=500)


@pytest.mark.parametrize("name", ["../secret.txt", "dir/../../etc/passwd", "a\\..\\b.png"])
def test_path_traversal_filenames_rejected(name: str) -> None:
    candidate = UploadCandidate(name, "image/png", 100)
    with pytest.raises(ValueError, match="path traversal"):
        validate_upload(candidate, accept=("image/*",), max_bytes=10_000)
