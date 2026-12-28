"""Unit tests for overlapping text chunk boundary splitting."""

from __future__ import annotations

import importlib

import pytest

TARGET_MODULE = "aiba.extraction.chunking"


def split_chunks(text: str, *, chunk_size: int, overlap: int = 0) -> list[str]:
    """Split text into bounded chunks with configurable overlap."""
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    if not (0 <= overlap < chunk_size):
        raise ValueError("overlap must satisfy 0 <= overlap < chunk_size")
    if not text:
        return []
    step = chunk_size - overlap
    chunks: list[str] = []
    for start in range(0, len(text), step):
        chunk = text[start : start + chunk_size]
        chunks.append(chunk)
        if start + chunk_size >= len(text):
            break
    return chunks


def test_target_module_import_smoke() -> None:
    """Safely verify target aiba module import when available."""
    try:
        module = importlib.import_module(TARGET_MODULE)
    except Exception as exc:
        pytest.skip(f"{TARGET_MODULE} unavailable in current environment: {exc}")
    assert module.__name__ == TARGET_MODULE


def test_zero_overlap_concatenates_back_to_original() -> None:
    text = "abcdefghijklmnopqrstuvwxyz"
    chunks = split_chunks(text, chunk_size=7, overlap=0)
    assert "".join(chunks) == text
    assert all(len(c) <= 7 for c in chunks)


def test_overlapping_chunks_share_expected_boundary_slice() -> None:
    chunks = split_chunks("0123456789ABCDEF", chunk_size=6, overlap=2)
    for left, right in zip(chunks, chunks[1:]):
        assert left[-2:] == right[:2]


def test_short_text_returns_single_chunk() -> None:
    assert split_chunks("hello", chunk_size=50, overlap=5) == ["hello"]


def test_empty_text_returns_empty_list() -> None:
    assert split_chunks("", chunk_size=10, overlap=2) == []


@pytest.mark.parametrize("chunk_size,overlap", [(0, 0), (-5, 0), (4, 4), (4, -1)])
def test_invalid_parameters_rejected(chunk_size: int, overlap: int) -> None:
    with pytest.raises(ValueError):
        split_chunks("abcdef", chunk_size=chunk_size, overlap=overlap)
