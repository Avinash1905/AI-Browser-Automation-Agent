from __future__ import annotations

import importlib

import pytest


def _levenshtein(a: list[str], b: list[str]) -> int:
    prev = list(range(len(b) + 1))
    for i, tok_a in enumerate(a, start=1):
        curr = [i] + [0] * len(b)
        for j, tok_b in enumerate(b, start=1):
            cost = 0 if tok_a == tok_b else 1
            curr[j] = min(curr[j - 1] + 1, prev[j] + 1, prev[j - 1] + cost)
        prev = curr
    return prev[-1]


def _normalized_similarity(a: list[str], b: list[str]) -> float:
    max_len = max(len(a), len(b))
    if max_len == 0:
        return 1.0
    return 1.0 - (_levenshtein(a, b) / max_len)


def _is_subsequence(expected: list[str], actual: list[str]) -> bool:
    it = iter(actual)
    return all(tok in it for tok in expected)


def test_aiba_eval_trajectory_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.eval.trajectory")
    except ImportError:
        pytest.skip("aiba.eval.trajectory is not installed in this environment")
    assert mod is not None


def test_identical_trajectories_have_zero_distance_and_unit_similarity() -> None:
    traj = ["goto", "type", "click", "assert"]
    assert _levenshtein(traj, traj) == 0
    assert _normalized_similarity(traj, traj) == 1.0


def test_edit_distance_is_symmetric() -> None:
    a = ["goto", "click", "wait", "submit"]
    b = ["goto", "scroll", "click", "submit"]
    assert _levenshtein(a, b) == _levenshtein(b, a)
    assert 0.0 <= _normalized_similarity(a, b) <= 1.0


def test_subsequence_match_allows_extra_exploratory_steps() -> None:
    expected = ["goto", "login", "checkout"]
    actual = ["goto", "dismiss_banner", "login", "scroll", "checkout"]
    assert _is_subsequence(expected, actual)
    assert not _is_subsequence(["checkout", "login"], actual)


def test_empty_trajectories_match_perfectly() -> None:
    assert _normalized_similarity([], []) == 1.0
    assert _is_subsequence([], ["goto"])
