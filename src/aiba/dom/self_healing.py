"""Self-healing DOM locator using element fingerprints and similarity scoring."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from aiba.core.exceptions import SelfHealError
from aiba.core.models import BoundingBox
from aiba.dom.a11y_tree import resolve_role
from aiba.dom.base import DomNode
from aiba.dom.selectors import SelectorGenerator

_TRACKED_ATTRS = (
    "data-testid",
    "id",
    "name",
    "aria-label",
    "placeholder",
    "type",
    "href",
    "title",
)


@dataclass(frozen=True, slots=True)
class ElementFingerprint:
    """Stable feature vector captured when a locator successfully matches."""

    tag: str
    role: str | None = None
    text: str = ""
    attributes: dict[str, str] = field(default_factory=dict)
    classes: frozenset[str] = field(default_factory=frozenset)
    ancestor_tags: tuple[str, ...] = ()
    bounds: BoundingBox | None = None
    original_selector: str = ""

    @classmethod
    def from_node(cls, node: DomNode, *, original_selector: str = "") -> ElementFingerprint:
        """Build a fingerprint from a live ``DomNode``."""
        tracked = {
            key: node.attributes[key]
            for key in _TRACKED_ATTRS
            if key in node.attributes and node.attributes[key].strip()
        }
        ancestors = tuple(anc.tag for anc in node.ancestors()[:5] if anc.is_element)
        return cls(
            tag=node.tag,
            role=resolve_role(node),
            text=node.text_content(),
            attributes=tracked,
            classes=frozenset(node.classes),
            ancestor_tags=ancestors,
            bounds=node.bounds,
            original_selector=original_selector,
        )


@dataclass(frozen=True, slots=True)
class SimilarityWeights:
    """Relative weights assigned to each similarity component."""

    tag: float = 0.20
    role: float = 0.12
    attributes: float = 0.28
    text: float = 0.18
    classes: float = 0.10
    ancestors: float = 0.07
    position: float = 0.05

    def normalized(self) -> dict[str, float]:
        total = (
            self.tag
            + self.role
            + self.attributes
            + self.text
            + self.classes
            + self.ancestors
            + self.position
        )
        if total <= 0.0:
            raise ValueError("Similarity weights must sum to a positive value.")
        return {
            "tag": self.tag / total,
            "role": self.role / total,
            "attributes": self.attributes / total,
            "text": self.text / total,
            "classes": self.classes / total,
            "ancestors": self.ancestors / total,
            "position": self.position / total,
        }


@dataclass(frozen=True, slots=True)
class HealMatch:
    """Candidate element returned by the self-healing resolver."""

    node: DomNode
    score: float
    healed_selector: str
    breakdown: dict[str, float]


def _text_similarity(a: str, b: str) -> float:
    left = a.strip().lower()
    right = b.strip().lower()
    if not left and not right:
        return 1.0
    if not left or not right:
        return 0.0
    if left == right:
        return 1.0
    return SequenceMatcher(None, left, right).ratio()


def _jaccard_similarity(left: frozenset[str], right: frozenset[str]) -> float:
    if not left and not right:
        return 1.0
    if not left or not right:
        return 0.0
    intersection = len(left & right)
    union = len(left | right)
    return intersection / union if union else 0.0


def _attr_similarity(expected: dict[str, str], actual: dict[str, str]) -> float:
    if not expected:
        return 0.5
    weighted_hits = 0.0
    total_weight = 0.0
    for key, val in expected.items():
        weight = 2.0 if key in {"data-testid", "id", "name", "aria-label"} else 1.0
        total_weight += weight
        other = actual.get(key, "")
        if not other:
            continue
        if other == val:
            weighted_hits += weight
        else:
            weighted_hits += weight * _text_similarity(val, other) * 0.7
    return weighted_hits / total_weight if total_weight else 0.0


def _sequence_similarity(left: tuple[str, ...], right: tuple[str, ...]) -> float:
    if not left and not right:
        return 1.0
    if not left or not right:
        return 0.0
    return SequenceMatcher(None, left, right).ratio()


def _position_similarity(a: BoundingBox | None, b: BoundingBox | None) -> float:
    if a is None or b is None:
        return 0.5
    ax, ay = a.center
    bx, by = b.center
    distance = math.hypot(ax - bx, ay - by)
    return math.exp(-distance / 400.0)


def score_candidate(
    target: ElementFingerprint,
    candidate: DomNode,
    *,
    weights: SimilarityWeights | None = None,
) -> tuple[float, dict[str, float]]:
    """Compute weighted similarity score in ``[0.0, 1.0]`` and breakdown."""
    w = (weights or SimilarityWeights()).normalized()
    cand_fp = ElementFingerprint.from_node(candidate)

    components = {
        "tag": 1.0 if target.tag == cand_fp.tag else 0.0,
        "role": 1.0 if target.role and target.role == cand_fp.role else (0.5 if target.role == cand_fp.role else 0.0),
        "attributes": _attr_similarity(target.attributes, cand_fp.attributes),
        "text": _text_similarity(target.text, cand_fp.text),
        "classes": _jaccard_similarity(target.classes, cand_fp.classes),
        "ancestors": _sequence_similarity(target.ancestor_tags, cand_fp.ancestor_tags),
        "position": _position_similarity(target.bounds, cand_fp.bounds),
    }
    total = sum(components[name] * w[name] for name in w)
    return round(total, 4), {k: round(v, 4) for k, v in components.items()}


class SelfHealingLocator:
    """Recover broken selectors by ranking DOM nodes against stored fingerprints."""

    def __init__(
        self,
        *,
        threshold: float = 0.65,
        weights: SimilarityWeights | None = None,
        selector_generator: SelectorGenerator | None = None,
    ) -> None:
        if not 0.0 <= threshold <= 1.0:
            raise ValueError("threshold must be between 0.0 and 1.0.")
        self.threshold = threshold
        self.weights = weights or SimilarityWeights()
        self.selector_generator = selector_generator or SelectorGenerator()

    def rank(self, root: DomNode, fingerprint: ElementFingerprint, *, limit: int = 5) -> list[HealMatch]:
        """Rank all visible element nodes in ``root`` against ``fingerprint``."""
        matches: list[HealMatch] = []
        for node in root.iter_elements(include_shadow=True):
            if node.is_hidden:
                continue
            score, breakdown = score_candidate(fingerprint, node, weights=self.weights)
            selector = self.selector_generator.best_selector(node, root)
            matches.append(
                HealMatch(
                    node=node,
                    score=score,
                    healed_selector=selector,
                    breakdown=breakdown,
                )
            )
        matches.sort(key=lambda item: item.score, reverse=True)
        return matches[:limit]

    def heal(self, root: DomNode, fingerprint: ElementFingerprint) -> HealMatch:
        """Return the best match meeting ``threshold`` or raise ``SelfHealError``."""
        ranked = self.rank(root, fingerprint, limit=1)
        if not ranked or ranked[0].score < self.threshold:
            best_score = ranked[0].score if ranked else 0.0
            raise SelfHealError(
                "Unable to self-heal locator above confidence threshold.",
                context={
                    "original_selector": fingerprint.original_selector,
                    "best_score": best_score,
                    "threshold": self.threshold,
                },
            )
        return ranked[0]
