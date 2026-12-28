"""Compact DOM element serializer with priority-based token-budget pruning."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from typing import Any

from aiba.core.exceptions import TokenBudgetError
from aiba.core.models import Viewport
from aiba.core.utils import normalize_whitespace, truncate_text
from aiba.dom.a11y_tree import compute_accessible_name, resolve_role
from aiba.dom.base import DomDocument, DomNode
from aiba.dom.interactive import InteractiveElementRanker, RankedElement
from aiba.dom.selectors import SelectorGenerator

_SAFE_ATTRS = ("id", "name", "type", "placeholder", "href", "value", "aria-label", "data-testid")


def estimate_tokens(text: str) -> int:
    """Fast deterministic token estimator (~4 characters per token)."""
    if not text:
        return 0
    return max(1, math.ceil(len(text) / 4))


@dataclass(frozen=True, slots=True)
class SerializedElement:
    """Compact, LLM-friendly representation of a DOM element."""

    index: int
    node_id: str
    tag: str
    role: str
    name: str
    selector: str
    score: float
    attributes: dict[str, str] = field(default_factory=dict)

    def to_line(self, *, max_name_len: int = 80) -> str:
        name = truncate_text(normalize_whitespace(self.name), max_name_len) if self.name else ""
        parts = [f"[{self.index}]", self.role]
        if name:
            parts.append(f'"{name}"')
        if self.attributes:
            attr_str = " ".join(f'{k}="{v}"' for k, v in sorted(self.attributes.items()))
            parts.append(f"({attr_str})")
        parts.append(f"-> {self.selector}")
        return " ".join(parts)

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "node_id": self.node_id,
            "tag": self.tag,
            "role": self.role,
            "name": self.name,
            "selector": self.selector,
            "score": self.score,
            "attributes": dict(self.attributes),
        }


@dataclass(frozen=True, slots=True)
class SerializationResult:
    """Serialized page context accompanied by budget accounting metrics."""

    content: str
    token_estimate: int
    token_budget: int
    included_count: int
    pruned_count: int
    elements: tuple[SerializedElement, ...] = ()


class ElementSerializer:
    """Serialize interactive DOM elements under a strict or soft token budget."""

    def __init__(
        self,
        *,
        token_budget: int = 2048,
        max_name_length: int = 80,
        max_attr_length: int = 60,
        strict_budget: bool = False,
        ranker: InteractiveElementRanker | None = None,
        selector_generator: SelectorGenerator | None = None,
    ) -> None:
        if token_budget < 16:
            raise ValueError("token_budget must be at least 16.")
        self.token_budget = token_budget
        self.max_name_length = max_name_length
        self.max_attr_length = max_attr_length
        self.strict_budget = strict_budget
        self.ranker = ranker or InteractiveElementRanker()
        self.selector_generator = selector_generator or SelectorGenerator()

    def _compact_attrs(self, node: DomNode) -> dict[str, str]:
        compacted: dict[str, str] = {}
        for attr in _SAFE_ATTRS:
            val = node.attributes.get(attr, "").strip()
            if val:
                compacted[attr] = truncate_text(val, self.max_attr_length)
        return compacted

    def _to_serialized(self, ranked: RankedElement, root: DomNode) -> SerializedElement:
        return SerializedElement(
            index=ranked.index,
            node_id=ranked.node.node_id,
            tag=ranked.node.tag,
            role=ranked.role,
            name=truncate_text(normalize_whitespace(ranked.name), self.max_name_length),
            selector=self.selector_generator.best_selector(ranked.node, root),
            score=ranked.score,
            attributes=self._compact_attrs(ranked.node),
        )

    def serialize_compact(
        self,
        doc: DomDocument,
        *,
        viewport: Viewport | None = None,
        token_budget: int | None = None,
    ) -> SerializationResult:
        """Render page header plus highest-ranked elements within token budget."""
        budget = self.token_budget if token_budget is None else token_budget
        header_lines: list[str] = []
        if doc.url:
            header_lines.append(f"URL: {doc.url}")
        if doc.title:
            header_lines.append(f"TITLE: {truncate_text(doc.title, 120)}")
        header = "\n".join(header_lines)
        header_tokens = estimate_tokens(header)
        if self.strict_budget and header_tokens > budget:
            raise TokenBudgetError(
                "Page header alone exceeds strict token budget.",
                context={"header_tokens": header_tokens, "token_budget": budget},
            )

        ranked_items = self.ranker.rank(doc, viewport=viewport)
        candidates = [self._to_serialized(item, doc.root) for item in ranked_items]

        selected: list[SerializedElement] = []
        lines: list[str] = [header] if header else []
        used_tokens = header_tokens

        for item in candidates:
            line = item.to_line(max_name_len=self.max_name_length)
            cost = estimate_tokens(line + "\n")
            if used_tokens + cost > budget:
                continue
            lines.append(line)
            selected.append(item)
            used_tokens += cost

        pruned = len(candidates) - len(selected)
        if pruned > 0:
            note = f"... ({pruned} lower-priority elements pruned for token budget)"
            if used_tokens + estimate_tokens(note) <= budget:
                lines.append(note)

        content = "\n".join(lines)
        return SerializationResult(
            content=content,
            token_estimate=estimate_tokens(content),
            token_budget=budget,
            included_count=len(selected),
            pruned_count=pruned,
            elements=tuple(selected),
        )

    def serialize_json(
        self,
        doc: DomDocument,
        *,
        viewport: Viewport | None = None,
        token_budget: int | None = None,
    ) -> SerializationResult:
        """Render a compact JSON payload pruned to fit inside ``token_budget``."""
        budget = self.token_budget if token_budget is None else token_budget
        ranked_items = self.ranker.rank(doc, viewport=viewport)
        candidates = [self._to_serialized(item, doc.root) for item in ranked_items]

        selected: list[SerializedElement] = []
        for item in candidates:
            tentative = [*selected, item]
            payload = {
                "url": doc.url,
                "title": doc.title,
                "elements": [elem.to_dict() for elem in tentative],
                "pruned": len(candidates) - len(tentative),
            }
            encoded = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
            if estimate_tokens(encoded) <= budget:
                selected.append(item)

        final_payload = {
            "url": doc.url,
            "title": doc.title,
            "elements": [elem.to_dict() for elem in selected],
            "pruned": len(candidates) - len(selected),
        }
        content = json.dumps(final_payload, separators=(",", ":"), ensure_ascii=False)
        tokens = estimate_tokens(content)
        if self.strict_budget and tokens > budget:
            raise TokenBudgetError(
                "Serialized JSON exceeds strict token budget.",
                context={"tokens": tokens, "token_budget": budget},
            )
        return SerializationResult(
            content=content,
            token_estimate=tokens,
            token_budget=budget,
            included_count=len(selected),
            pruned_count=len(candidates) - len(selected),
            elements=tuple(selected),
        )

    def serialize_node_summary(self, node: DomNode, doc: DomDocument | None = None) -> str:
        """Return a concise single-line summary for any individual DOM node."""
        role = resolve_role(node) or node.tag
        name = truncate_text(compute_accessible_name(node, doc), self.max_name_length)
        if name:
            return f"<{node.tag}> [{role}] \"{name}\" (#{node.node_id})"
        return f"<{node.tag}> [{role}] (#{node.node_id})"
