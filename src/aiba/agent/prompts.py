"""Prompt templates and budget-aware context packing for browser agents."""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from typing import Any

_VAR_RE = re.compile(r"\{\{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\}\}")


def estimate_tokens(text: str) -> int:
    """Estimate token count using a lightweight character heuristic (~4 chars/token)."""
    if not text:
        return 0
    return max(1, math.ceil(len(text) / 4))


def truncate_text(text: str, max_chars: int, suffix: str = "\n...[truncated]") -> str:
    """Truncate ``text`` cleanly to at most ``max_chars`` characters."""
    if max_chars <= 0:
        return ""
    if len(text) <= max_chars:
        return text
    if max_chars <= len(suffix):
        return text[:max_chars]
    return text[: max_chars - len(suffix)].rstrip() + suffix


@dataclass(frozen=True, slots=True)
class PromptTemplate:
    """Named prompt template with ``{{variable}}`` placeholders."""

    name: str
    template: str
    required_vars: tuple[str, ...] = ()
    description: str = ""

    def variables(self) -> frozenset[str]:
        """Return all placeholder names referenced by the template."""
        return frozenset(_VAR_RE.findall(self.template))

    def render(self, values: dict[str, Any]) -> str:
        """Substitute placeholders, raising ``KeyError`` if required values are missing."""
        required = set(self.required_vars) or set(self.variables())
        missing = sorted(var for var in required if var not in values)
        if missing:
            raise KeyError(
                f"Template {self.name!r} missing required variables: {', '.join(missing)}"
            )

        def _replace(match: re.Match[str]) -> str:
            key = match.group(1)
            val = values.get(key, "")
            if isinstance(val, (dict, list)):
                return json.dumps(val, ensure_ascii=False)
            return str(val)

        return _VAR_RE.sub(_replace, self.template).strip()


@dataclass(frozen=True, slots=True)
class ContextSection:
    """Discrete block of prompt context ranked by packing priority."""

    name: str
    content: str
    priority: int = 50
    required: bool = False
    truncatable: bool = True
    max_chars: int | None = None

    def rendered_block(self, text: str | None = None) -> str:
        """Wrap content with a clear section header."""
        body = self.content if text is None else text
        return f"## {self.name}\n{body.strip()}"


@dataclass(frozen=True, slots=True)
class PackedPrompt:
    """Result of packing multiple :class:`ContextSection` items into a budget."""

    text: str
    estimated_tokens: int
    budget_tokens: int
    included_sections: tuple[str, ...]
    truncated_sections: tuple[str, ...]
    dropped_sections: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        """Return packing telemetry as a dictionary."""
        return {
            "estimated_tokens": self.estimated_tokens,
            "budget_tokens": self.budget_tokens,
            "included_sections": list(self.included_sections),
            "truncated_sections": list(self.truncated_sections),
            "dropped_sections": list(self.dropped_sections),
        }


class ContextPacker:
    """Packs prioritized sections into a token budget with graceful truncation."""

    def __init__(self, max_tokens: int = 2048, separator: str = "\n\n") -> None:
        if max_tokens < 32:
            raise ValueError("max_tokens must be at least 32")
        self.max_tokens = max_tokens
        self.separator = separator

    def pack(self, sections: list[ContextSection]) -> PackedPrompt:
        """Pack sections into ``max_tokens``, preserving required and high-priority items."""
        max_chars = self.max_tokens * 4
        ordered = sorted(
            enumerate(sections),
            key=lambda item: (not item[1].required, -item[1].priority, item[0]),
        )

        selected: list[tuple[int, str, str]] = []
        truncated: list[str] = []
        dropped: list[str] = []
        used_chars = 0
        sep_len = len(self.separator)

        for idx, section in ordered:
            raw = section.content.strip()
            if not raw and not section.required:
                dropped.append(section.name)
                continue
            if section.max_chars is not None and len(raw) > section.max_chars:
                raw = truncate_text(raw, section.max_chars)
                truncated.append(section.name)

            block = section.rendered_block(raw)
            cost = len(block) + (sep_len if selected else 0)
            remaining = max_chars - used_chars - (sep_len if selected else 0)

            if cost <= max_chars - used_chars:
                selected.append((idx, section.name, block))
                used_chars += cost
                continue

            if section.required and not section.truncatable:
                selected.append((idx, section.name, block))
                used_chars += cost
                continue

            header_overhead = len(f"## {section.name}\n")
            available_body = remaining - header_overhead
            if section.truncatable and available_body >= 24:
                clipped = truncate_text(raw, available_body)
                block = section.rendered_block(clipped)
                selected.append((idx, section.name, block))
                if section.name not in truncated:
                    truncated.append(section.name)
                used_chars += len(block) + (sep_len if len(selected) > 1 else 0)
            else:
                dropped.append(section.name)

        selected.sort(key=lambda item: item[0])
        final_text = self.separator.join(block for _, _, block in selected)
        included = tuple(name for _, name, _ in selected)
        return PackedPrompt(
            text=final_text,
            estimated_tokens=estimate_tokens(final_text),
            budget_tokens=self.max_tokens,
            included_sections=included,
            truncated_sections=tuple(truncated),
            dropped_sections=tuple(dropped),
        )


@dataclass(slots=True)
class PromptLibrary:
    """In-memory registry of reusable prompt templates."""

    templates: dict[str, PromptTemplate] = field(default_factory=dict)

    def register(self, template: PromptTemplate) -> None:
        """Add or overwrite a template in the library."""
        self.templates[template.name] = template

    def get(self, name: str) -> PromptTemplate:
        """Fetch a template by name."""
        return self.templates[name]

    def render(self, name: str, values: dict[str, Any]) -> str:
        """Render a named template with ``values``."""
        return self.get(name).render(values)


REACT_SYSTEM_TEMPLATE = PromptTemplate(
    name="react_system",
    description="System instructions for ReAct browser agent.",
    required_vars=("goal", "tools"),
    template=(
        "You are a careful browser automation agent.\n"
        "Goal: {{goal}}\n"
        "Available tools (JSON schema): {{tools}}\n"
        "Respond strictly as JSON with keys: rationale, action, arguments, confidence."
    ),
)

REACT_STEP_TEMPLATE = PromptTemplate(
    name="react_step",
    description="Per-step observation prompt for ReAct loop.",
    required_vars=("step", "url", "title", "excerpt"),
    template=(
        "Step {{step}}\n"
        "Current URL: {{url}}\n"
        "Page Title: {{title}}\n"
        "Visible Content:\n{{excerpt}}"
    ),
)

PLANNER_TEMPLATE = PromptTemplate(
    name="planner",
    description="Goal decomposition prompt.",
    required_vars=("goal",),
    template=(
        "Decompose the following browser automation goal into ordered steps:\n"
        "{{goal}}\n"
        "Prefer minimal, verifiable actions and explicit target URLs or selectors."
    ),
)

RECOVERY_TEMPLATE = PromptTemplate(
    name="recovery",
    description="Prompt emitted when the agent stalls or loops.",
    required_vars=("diagnosis", "last_url", "recent_actions"),
    template=(
        "Progress stall detected: {{diagnosis}}.\n"
        "Last URL: {{last_url}}\n"
        "Recent actions: {{recent_actions}}\n"
        "Propose a different action or finish with an explanation."
    ),
)


def default_prompt_library() -> PromptLibrary:
    """Create a :class:`PromptLibrary` populated with built-in templates."""
    lib = PromptLibrary()
    for tpl in (
        REACT_SYSTEM_TEMPLATE,
        REACT_STEP_TEMPLATE,
        PLANNER_TEMPLATE,
        RECOVERY_TEMPLATE,
    ):
        lib.register(tpl)
    return lib
