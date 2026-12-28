"""Color histogram computation, entropy metrics, and blank-screen detection."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import math

from .base import ColorSpace, Frame


class ScreenState(str, Enum):
    """High-level visual health state inferred from a captured frame."""

    CONTENT = "content"
    BLANK_LIGHT = "blank_light"
    BLANK_DARK = "blank_dark"
    SOLID = "solid"
    LOW_CONTRAST = "low_contrast"


@dataclass(frozen=True, slots=True)
class ColorHistogram:
    """Binned intensity distributions across luminance and RGB channels."""

    bins: int
    total_pixels: int
    luminance: tuple[int, ...]
    red: tuple[int, ...]
    green: tuple[int, ...]
    blue: tuple[int, ...]

    def normalized_luminance(self) -> tuple[float, ...]:
        """Return luminance bin probabilities summing to 1.0."""
        denom = float(self.total_pixels) if self.total_pixels else 1.0
        return tuple(count / denom for count in self.luminance)

    def dominant_bin_ratio(self) -> float:
        """Fraction of pixels residing in the single most common luminance bin."""
        if not self.total_pixels:
            return 1.0
        return max(self.luminance) / self.total_pixels

    def entropy(self) -> float:
        """Compute Shannon entropy (bits) of the luminance distribution."""
        if not self.total_pixels:
            return 0.0
        ent = 0.0
        total = float(self.total_pixels)
        for count in self.luminance:
            if count > 0:
                p = count / total
                ent -= p * math.log2(p)
        return ent

    def active_bins(self, min_ratio: float = 0.001) -> int:
        """Count luminance bins containing at least ``min_ratio`` of pixels."""
        threshold = self.total_pixels * min_ratio
        return sum(1 for count in self.luminance if count >= threshold)


@dataclass(frozen=True, slots=True)
class BlankCheckResult:
    """Diagnostic outcome for blank or stalled-render frame detection."""

    is_blank: bool
    state: ScreenState
    mean_luminance: float
    std_luminance: float
    entropy: float
    dominant_ratio: float
    reason: str


def compute_histogram(frame: Frame, bins: int = 32) -> ColorHistogram:
    """Compute luminance and RGB histograms quantized into ``bins`` buckets."""
    if not (2 <= bins <= 256):
        raise ValueError("bins must be in [2, 256]")
    lum_hist = [0] * bins
    r_hist = [0] * bins
    g_hist = [0] * bins
    b_hist = [0] * bins

    src = frame.pixels
    c = frame.channels
    total = frame.width * frame.height
    scale = bins / 256.0

    for i in range(total):
        base = i * c
        if frame.color_space is ColorSpace.GRAY:
            r = g = b = src[base]
            lum = r
        else:
            r, g, b = src[base], src[base + 1], src[base + 2]
            lum = (77 * r + 150 * g + 29 * b) >> 8
        lum_hist[min(bins - 1, int(lum * scale))] += 1
        r_hist[min(bins - 1, int(r * scale))] += 1
        g_hist[min(bins - 1, int(g * scale))] += 1
        b_hist[min(bins - 1, int(b * scale))] += 1

    return ColorHistogram(
        bins=bins,
        total_pixels=total,
        luminance=tuple(lum_hist),
        red=tuple(r_hist),
        green=tuple(g_hist),
        blue=tuple(b_hist),
    )


def histogram_distance(a: ColorHistogram, b: ColorHistogram) -> float:
    """Compute Bhattacharyya-inspired Hellinger distance in ``[0, 1]``."""
    if a.bins != b.bins:
        raise ValueError("Histograms must share the same bin count")
    pa = a.normalized_luminance()
    pb = b.normalized_luminance()
    bc = sum(math.sqrt(x * y) for x, y in zip(pa, pb))
    return math.sqrt(max(0.0, 1.0 - min(1.0, bc)))


def luminance_stats(frame: Frame) -> tuple[float, float]:
    """Return ``(mean, stddev)`` of frame luminance in ``[0, 255]``."""
    gray = frame.to_grayscale()
    px = gray.pixels
    n = len(px)
    if n == 0:
        return 0.0, 0.0
    mean = sum(px) / n
    var = sum((v - mean) * (v - mean) for v in px) / n
    return mean, math.sqrt(var)


def detect_blank_screen(
    frame: Frame,
    *,
    dominant_ratio_threshold: float = 0.985,
    std_threshold: float = 3.5,
    entropy_threshold: float = 0.35,
    bins: int = 32,
) -> BlankCheckResult:
    """Determine whether ``frame`` appears blank, solid, or near-empty."""
    hist = compute_histogram(frame, bins=bins)
    mean_lum, std_lum = luminance_stats(frame)
    entropy = hist.entropy()
    dominant = hist.dominant_bin_ratio()

    if dominant >= dominant_ratio_threshold and std_lum <= std_threshold:
        if mean_lum >= 225.0:
            return BlankCheckResult(
                is_blank=True,
                state=ScreenState.BLANK_LIGHT,
                mean_luminance=mean_lum,
                std_luminance=std_lum,
                entropy=entropy,
                dominant_ratio=dominant,
                reason="Frame is nearly uniform light background",
            )
        if mean_lum <= 25.0:
            return BlankCheckResult(
                is_blank=True,
                state=ScreenState.BLANK_DARK,
                mean_luminance=mean_lum,
                std_luminance=std_lum,
                entropy=entropy,
                dominant_ratio=dominant,
                reason="Frame is nearly uniform dark background",
            )
        return BlankCheckResult(
            is_blank=True,
            state=ScreenState.SOLID,
            mean_luminance=mean_lum,
            std_luminance=std_lum,
            entropy=entropy,
            dominant_ratio=dominant,
            reason="Frame is dominated by a single solid color",
        )

    if entropy <= entropy_threshold and std_lum <= std_threshold * 2.0:
        return BlankCheckResult(
            is_blank=True,
            state=ScreenState.LOW_CONTRAST,
            mean_luminance=mean_lum,
            std_luminance=std_lum,
            entropy=entropy,
            dominant_ratio=dominant,
            reason="Frame has extremely low entropy and contrast",
        )

    return BlankCheckResult(
        is_blank=False,
        state=ScreenState.CONTENT,
        mean_luminance=mean_lum,
        std_luminance=std_lum,
        entropy=entropy,
        dominant_ratio=dominant,
        reason="Frame contains sufficient visual variation",
    )


def is_low_information_frame(frame: Frame, min_entropy: float = 0.6) -> bool:
    """Quick predicate returning ``True`` when luminance entropy is below ``min_entropy``."""
    return compute_histogram(frame, bins=32).entropy() < min_entropy
