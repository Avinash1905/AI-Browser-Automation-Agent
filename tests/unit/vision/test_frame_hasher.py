from __future__ import annotations

import importlib
from collections.abc import Sequence

import pytest


def _dhash_bits(grid: Sequence[Sequence[int]]) -> int:
    """Compute a row-wise difference hash bitmask for a grayscale pixel grid."""
    bits = 0
    for row in grid:
        if len(row) < 2:
            raise ValueError("each row must contain at least 2 pixels")
        for idx in range(len(row) - 1):
            bits = (bits << 1) | (1 if row[idx] < row[idx + 1] else 0)
    return bits


def _hamming_distance(a: int, b: int) -> int:
    if a < 0 or b < 0:
        raise ValueError("hash values must be non-negative")
    return (a ^ b).bit_count()


def _is_duplicate(a: int, b: int, max_distance: int = 4) -> bool:
    return _hamming_distance(a, b) <= max_distance


def test_aiba_frame_hasher_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.vision.frame_hasher")
    except ImportError:
        pytest.skip("aiba.vision.frame_hasher is not installed in this environment")
    assert mod is not None


def test_dhash_identical_frames_have_zero_distance() -> None:
    frame = [
        [10, 20, 30, 40],
        [50, 40, 30, 20],
        [5, 5, 10, 10],
    ]
    h = _dhash_bits(frame)
    assert _hamming_distance(h, h) == 0
    assert _is_duplicate(h, h, max_distance=0)


def test_dhash_is_invariant_under_uniform_brightness_shift() -> None:
    base = [[10, 30, 20, 50], [100, 90, 110, 120]]
    shifted = [[px + 25 for px in row] for row in base]
    assert _dhash_bits(base) == _dhash_bits(shifted)


def test_hamming_distance_is_symmetric() -> None:
    a = _dhash_bits([[1, 2, 3, 4], [4, 3, 2, 1]])
    b = _dhash_bits([[1, 0, 3, 2], [4, 5, 2, 1]])
    assert _hamming_distance(a, b) == _hamming_distance(b, a)


def test_hamming_distance_obeys_triangle_inequality() -> None:
    h1 = _dhash_bits([[0, 10, 20, 30], [0, 5, 10, 15]])
    h2 = _dhash_bits([[0, 10, 5, 30], [20, 5, 10, 15]])
    h3 = _dhash_bits([[30, 20, 10, 0], [15, 10, 5, 0]])
    assert _hamming_distance(h1, h3) <= _hamming_distance(h1, h2) + _hamming_distance(h2, h3)


def test_dhash_bit_length_matches_horizontal_pairs() -> None:
    grid = [[0, 1, 2, 3, 4], [0, 1, 2, 3, 4]]
    max_bits = len(grid) * (len(grid[0]) - 1)
    assert _dhash_bits(grid) == (1 << max_bits) - 1


def test_dhash_rejects_narrow_rows() -> None:
    with pytest.raises(ValueError, match="at least 2 pixels"):
        _dhash_bits([[42]])


def test_hamming_distance_rejects_negative_inputs() -> None:
    with pytest.raises(ValueError, match="non-negative"):
        _hamming_distance(-1, 0)
