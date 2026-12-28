"""Pluggable OCR fallback adapter with pure-stdlib text-line region detection."""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Protocol, Sequence

from .base import BoundingBox, Frame, VisualElement
from .cropping import crop_frame


@dataclass(frozen=True, slots=True)
class OcrLine:
    """Single recognized or candidate text span grounded to a pixel box."""

    text: str
    box: BoundingBox
    confidence: float = 0.0
    source: str = "ocr"

    def normalized_text(self) -> str:
        """Collapse redundant whitespace and strip outer padding."""
        return re.sub(r"\s+", " ", self.text).strip()

    def to_visual_element(self, element_id: int) -> VisualElement:
        """Convert this OCR line into a :class:`VisualElement`."""
        return VisualElement(
            element_id=element_id,
            box=self.box,
            label="text",
            confidence=max(0.0, min(1.0, self.confidence)),
            text=self.normalized_text(),
            attributes={"source": self.source},
        )


@dataclass(frozen=True, slots=True)
class OcrResult:
    """Structured output returned by an OCR adapter invocation."""

    lines: tuple[OcrLine, ...] = field(default_factory=tuple)
    backend: str = "none"
    used_fallback: bool = False

    @property
    def full_text(self) -> str:
        """Concatenate non-empty recognized lines in top-to-bottom order."""
        return "\n".join(line.normalized_text() for line in self.lines if line.normalized_text())

    def find_text(self, query: str, *, case_sensitive: bool = False) -> list[OcrLine]:
        """Return OCR lines whose normalized text contains ``query``."""
        needle = query if case_sensitive else query.lower()
        matches: list[OcrLine] = []
        for line in self.lines:
            hay = line.normalized_text()
            if not case_sensitive:
                hay = hay.lower()
            if needle in hay:
                matches.append(line)
        return matches


class OcrBackend(Protocol):
    """Protocol implemented by concrete OCR engines or test doubles."""

    name: str

    def recognize(self, frame: Frame) -> Sequence[OcrLine]:
        """Extract text lines from ``frame``."""


def detect_text_line_boxes(
    frame: Frame,
    contrast_threshold: int = 40,
    min_row_density: float = 0.02,
    min_line_height: int = 4,
    max_line_height: int = 64,
    merge_gap: int = 10,
) -> list[BoundingBox]:
    """Detect horizontal candidate text lines via row-projection edge density."""
    gray = frame.to_grayscale()
    px = gray.pixels
    w, h = gray.width, gray.height
    if w < 2 or h < min_line_height:
        return []

    active_rows: list[tuple[int, int, int]] = []
    for y in range(h):
        row = y * w
        edges = 0
        min_x, max_x = w, -1
        for x in range(1, w):
            if abs(px[row + x] - px[row + x - 1]) >= contrast_threshold:
                edges += 1
                if x - 1 < min_x:
                    min_x = x - 1
                if x > max_x:
                    max_x = x
        if edges / w >= min_row_density and max_x >= min_x:
            active_rows.append((y, min_x, max_x + 1))

    if not active_rows:
        return []

    bands: list[tuple[int, int, int, int]] = []
    start_y, bx1, bx2 = active_rows[0]
    prev_y = start_y
    for y, rx1, rx2 in active_rows[1:]:
        if y - prev_y <= 2:
            prev_y = y
            bx1 = min(bx1, rx1)
            bx2 = max(bx2, rx2)
        else:
            bands.append((start_y, prev_y + 1, bx1, bx2))
            start_y, prev_y, bx1, bx2 = y, y, rx1, rx2
    bands.append((start_y, prev_y + 1, bx1, bx2))

    boxes: list[BoundingBox] = []
    for y1, y2, x1, x2 in bands:
        bh = y2 - y1
        if not (min_line_height <= bh <= max_line_height):
            continue
        if x2 - x1 < 4:
            continue
        if (
            boxes
            and abs(boxes[-1].y - y1) <= 2
            and (x1 - boxes[-1].x2) <= merge_gap
        ):
            prev = boxes[-1]
            boxes[-1] = BoundingBox.from_xyxy(
                min(prev.x, x1),
                min(prev.y, y1),
                max(prev.x2, x2),
                max(prev.y2, y2),
            )
        else:
            boxes.append(BoundingBox.from_xyxy(x1, y1, x2, y2))
    return boxes


class HeuristicTextRegionBackend:
    """Pure-stdlib fallback backend emitting detected candidate text regions."""

    name = "heuristic-regions"

    def __init__(self, contrast_threshold: int = 40) -> None:
        self.contrast_threshold = contrast_threshold

    def recognize(self, frame: Frame) -> Sequence[OcrLine]:
        boxes = detect_text_line_boxes(frame, contrast_threshold=self.contrast_threshold)
        return [
            OcrLine(
                text="",
                box=box,
                confidence=0.35,
                source=self.name,
            )
            for box in boxes
        ]


class OcrFallbackAdapter:
    """Coordinates an optional primary OCR engine with heuristic fallback."""

    def __init__(
        self,
        backends: Sequence[OcrBackend] = (),
        *,
        min_confidence: float = 0.25,
        region_fallback: OcrBackend | None = None,
    ) -> None:
        self.backends = tuple(backends)
        self.min_confidence = min_confidence
        self.region_fallback = region_fallback or HeuristicTextRegionBackend()

    def _clean_lines(
        self,
        lines: Sequence[OcrLine],
        offset_x: int = 0,
        offset_y: int = 0,
    ) -> tuple[OcrLine, ...]:
        cleaned: list[OcrLine] = []
        for line in lines:
            if line.confidence < self.min_confidence:
                continue
            shifted = BoundingBox(
                line.box.x + offset_x,
                line.box.y + offset_y,
                line.box.width,
                line.box.height,
            )
            cleaned.append(
                OcrLine(
                    text=line.normalized_text(),
                    box=shifted,
                    confidence=line.confidence,
                    source=line.source,
                )
            )
        cleaned.sort(key=lambda ln: (ln.box.y, ln.box.x))
        return tuple(cleaned)

    def extract(self, frame: Frame, region: BoundingBox | None = None) -> OcrResult:
        """Run configured OCR backends on ``frame`` (or ``region``), falling back gracefully."""
        if region is not None:
            clipped = region.clip(frame.width, frame.height)
            target = crop_frame(frame, clipped)
            ox, oy = clipped.x, clipped.y
        else:
            target = frame
            ox, oy = 0, 0

        for backend in self.backends:
            try:
                raw_lines = backend.recognize(target)
            except Exception:
                continue
            cleaned = self._clean_lines(raw_lines, offset_x=ox, offset_y=oy)
            if cleaned:
                return OcrResult(lines=cleaned, backend=backend.name, used_fallback=False)

        fallback_lines = self.region_fallback.recognize(target)
        return OcrResult(
            lines=self._clean_lines(fallback_lines, offset_x=ox, offset_y=oy),
            backend=self.region_fallback.name,
            used_fallback=True,
        )
