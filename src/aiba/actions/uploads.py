"""Drag-and-drop and sandboxed file-upload action helpers."""

from __future__ import annotations

import mimetypes
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from aiba.actions.base import (
    ActionContext,
    ActionKind,
    ActionResult,
    ActionSpec,
    ActionValidationError,
)
from aiba.browser.base import ElementNotFoundError


@dataclass(slots=True)
class UploadFileInfo:
    """Validated metadata for a file approved for browser upload."""

    path: Path
    size_bytes: int
    mime_type: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.path.name,
            "size_bytes": self.size_bytes,
            "mime_type": self.mime_type,
        }


class FileUploadValidator:
    """Validates upload paths against root directory, size, and extension policies."""

    def __init__(
        self,
        *,
        allowed_roots: tuple[Path, ...] | None = None,
        allowed_extensions: frozenset[str] | None = None,
        max_file_bytes: int = 25 * 1024 * 1024,
        max_files: int = 10,
    ) -> None:
        self.allowed_roots = tuple(r.resolve() for r in allowed_roots) if allowed_roots else None
        self.allowed_extensions = (
            frozenset(e.lower() if e.startswith(".") else f".{e.lower()}" for e in allowed_extensions)
            if allowed_extensions is not None
            else None
        )
        self.max_file_bytes = max_file_bytes
        self.max_files = max_files

    def validate_paths(self, raw_paths: list[str | Path]) -> list[UploadFileInfo]:
        if not raw_paths:
            raise ActionValidationError("At least one file path must be provided for upload.")
        if len(raw_paths) > self.max_files:
            raise ActionValidationError(f"Too many files ({len(raw_paths)}); maximum is {self.max_files}.")

        validated: list[UploadFileInfo] = []
        for raw in raw_paths:
            path = Path(raw).resolve()
            if self.allowed_roots is not None:
                if not any(root in path.parents or path == root for root in self.allowed_roots):
                    raise ActionValidationError(f"Upload path '{path}' is outside allowed roots.")
            if not path.exists() or not path.is_file():
                raise ActionValidationError(f"Upload file does not exist: {path}")
            if self.allowed_extensions is not None and path.suffix.lower() not in self.allowed_extensions:
                raise ActionValidationError(
                    f"File extension '{path.suffix}' is not permitted for upload."
                )
            size = path.stat().st_size
            if size > self.max_file_bytes:
                raise ActionValidationError(
                    f"File '{path.name}' ({size} bytes) exceeds limit of {self.max_file_bytes} bytes."
                )
            mime_type, _ = mimetypes.guess_type(path.name)
            validated.append(
                UploadFileInfo(
                    path=path,
                    size_bytes=size,
                    mime_type=mime_type or "application/octet-stream",
                )
            )
        return validated


class FileUploadHandler:
    """Attaches validated local files to an ``<input type='file'>`` element."""

    def __init__(self, validator: FileUploadValidator | None = None) -> None:
        self.validator = validator or FileUploadValidator()

    async def handle(self, spec: ActionSpec, ctx: ActionContext) -> ActionResult:
        selector = spec.require_selector()
        raw_files = spec.require_param("files")
        if isinstance(raw_files, (str, Path)):
            file_list: list[str | Path] = [raw_files]
        elif isinstance(raw_files, list):
            file_list = [Path(f) for f in raw_files]
        else:
            raise ActionValidationError("Parameter 'files' must be a path or list of paths.")

        validated = self.validator.validate_paths(file_list)
        element = await ctx.driver.query_selector(selector)
        if element is None:
            raise ElementNotFoundError(selector)
        if element.tag.lower() == "input" and element.get_attr("type", "file").lower() != "file":
            raise ActionValidationError(f"Element '{selector}' is not a file input.")

        resolved_paths = [str(item.path) for item in validated]
        if hasattr(ctx.driver, "set_input_files"):
            await ctx.driver.set_input_files(selector, resolved_paths)
        else:
            await ctx.driver.evaluate(
                "({selector, names}) => { "
                "const el = document.querySelector(selector); if (!el) return false; "
                "el.dataset.aibaUploaded = names.join(','); "
                "el.dispatchEvent(new Event('change', {bubbles: true})); "
                "return true; }",
                {"selector": selector, "names": [item.path.name for item in validated]},
            )
        return ActionResult.success(
            spec,
            data={
                "selector": selector,
                "files": [item.to_dict() for item in validated],
                "count": len(validated),
            },
        )


class DragAndDropHandler:
    """Drags a source DOM element and drops it onto a target element."""

    async def handle(self, spec: ActionSpec, ctx: ActionContext) -> ActionResult:
        source_selector = spec.selector or str(spec.require_param("source"))
        target_selector = str(spec.require_param("target"))
        if source_selector == target_selector:
            raise ActionValidationError("Drag source and drop target selectors must differ.")

        source_el = await ctx.driver.query_selector(source_selector)
        if source_el is None:
            raise ElementNotFoundError(source_selector)
        target_el = await ctx.driver.query_selector(target_selector)
        if target_el is None:
            raise ElementNotFoundError(target_selector)

        await ctx.driver.evaluate(
            "({source, target}) => { "
            "const src = document.querySelector(source); "
            "const dst = document.querySelector(target); "
            "if (!src || !dst) return false; "
            "const dt = new DataTransfer(); "
            "src.dispatchEvent(new DragEvent('dragstart', {bubbles: true, dataTransfer: dt})); "
            "dst.dispatchEvent(new DragEvent('dragover', {bubbles: true, cancelable: true, dataTransfer: dt})); "
            "dst.dispatchEvent(new DragEvent('drop', {bubbles: true, cancelable: true, dataTransfer: dt})); "
            "src.dispatchEvent(new DragEvent('dragend', {bubbles: true, dataTransfer: dt})); "
            "return true; }",
            {"source": source_selector, "target": target_selector},
        )
        return ActionResult.success(
            spec,
            data={"source": source_selector, "target": target_selector, "dropped": True},
        )


def make_upload_handlers(validator: FileUploadValidator | None = None) -> dict[ActionKind, Any]:
    """Return mapping of upload and drag-and-drop handlers."""
    return {
        ActionKind.UPLOAD: FileUploadHandler(validator=validator),
        ActionKind.DRAG_DROP: DragAndDropHandler(),
    }
