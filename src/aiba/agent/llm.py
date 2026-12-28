"""Provider-agnostic LLM adapter with retries and deterministic fallback."""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

_URL_RE = re.compile(r"https?://[^\s'\"<>]+")
_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL | re.IGNORECASE)


class LLMAdapterError(RuntimeError):
    """Raised when both primary and fallback LLM providers fail."""


@dataclass(frozen=True, slots=True)
class LLMMessage:
    """Single chat message passed to an LLM provider."""

    role: str
    content: str


@dataclass(frozen=True, slots=True)
class LLMRequest:
    """Normalized request payload sent across providers."""

    messages: tuple[LLMMessage, ...]
    model: str = "default"
    temperature: float = 0.0
    max_tokens: int = 512
    metadata: dict[str, Any] = field(default_factory=dict)

    def combined_text(self) -> str:
        """Join message contents for heuristic fallback inspection."""
        return "\n".join(msg.content for msg in self.messages)


@dataclass(frozen=True, slots=True)
class LLMUsage:
    """Token usage accounting for a single completion."""

    prompt_tokens: int = 0
    completion_tokens: int = 0

    @property
    def total_tokens(self) -> int:
        """Return sum of prompt and completion tokens."""
        return self.prompt_tokens + self.completion_tokens


@dataclass(frozen=True, slots=True)
class LLMResponse:
    """Normalized response returned by :class:`LLMAdapter`."""

    content: str
    model: str
    provider: str
    usage: LLMUsage = field(default_factory=LLMUsage)
    latency_ms: float = 0.0
    used_fallback: bool = False
    error_context: str | None = None


class LLMProvider(Protocol):
    """Minimal synchronous interface implemented by LLM backends."""

    name: str

    def generate(self, request: LLMRequest) -> LLMResponse:
        """Produce a completion for ``request``."""


class CallableProvider:
    """Wraps a plain callable ``(LLMRequest) -> str`` as an :class:`LLMProvider`."""

    def __init__(self, fn: Callable[[LLMRequest], str], name: str = "callable") -> None:
        self._fn = fn
        self.name = name

    def generate(self, request: LLMRequest) -> LLMResponse:
        started = time.perf_counter()
        content = self._fn(request)
        latency_ms = (time.perf_counter() - started) * 1000.0
        prompt_tokens = max(1, len(request.combined_text()) // 4)
        completion_tokens = max(1, len(content) // 4)
        return LLMResponse(
            content=content,
            model=request.model,
            provider=self.name,
            usage=LLMUsage(prompt_tokens, completion_tokens),
            latency_ms=latency_ms,
        )


class DeterministicFallbackProvider:
    """Rule-based local provider returning predictable JSON browser actions."""

    name = "deterministic_fallback"

    def generate(self, request: LLMRequest) -> LLMResponse:
        started = time.perf_counter()
        text = request.combined_text()
        lower = text.lower()
        payload = self._decide(text, lower)
        content = json.dumps(payload)
        latency_ms = (time.perf_counter() - started) * 1000.0
        prompt_tokens = max(1, len(text) // 4)
        completion_tokens = max(1, len(content) // 4)
        return LLMResponse(
            content=content,
            model="fallback-rules-v1",
            provider=self.name,
            usage=LLMUsage(prompt_tokens, completion_tokens),
            latency_ms=latency_ms,
            used_fallback=True,
        )

    def _decide(self, text: str, lower: str) -> dict[str, Any]:
        url_match = _URL_RE.search(text)
        if url_match and ("navigate" in lower or "go to" in lower or "visit" in lower):
            return {
                "rationale": "Deterministic rule matched navigation intent with explicit URL.",
                "action": "navigate",
                "arguments": {"url": url_match.group(0)},
                "confidence": 0.65,
            }
        if any(word in lower for word in ("extract", "scrape", "read text", "collect")):
            return {
                "rationale": "Deterministic rule matched content extraction intent.",
                "action": "extract_text",
                "arguments": {"selector": "body"},
                "confidence": 0.6,
            }
        if "stall" in lower or "loop" in lower:
            return {
                "rationale": "Fallback detected stall notice; stopping safely.",
                "action": "finish",
                "arguments": {"answer": "Stopped after stall detection under fallback policy."},
                "confidence": 0.55,
            }
        return {
            "rationale": "No specific rule matched; finishing with summary.",
            "action": "finish",
            "arguments": {"answer": "Fallback completed without external LLM response."},
            "confidence": 0.4,
        }


def extract_json_object(text: str) -> dict[str, Any]:
    """Extract the first JSON object from plain text or a fenced markdown block."""
    stripped = text.strip()
    if stripped.startswith("{") and stripped.endswith("}"):
        parsed = json.loads(stripped)
        if isinstance(parsed, dict):
            return parsed

    fence_match = _JSON_FENCE_RE.search(stripped)
    if fence_match:
        parsed = json.loads(fence_match.group(1))
        if isinstance(parsed, dict):
            return parsed

    start = stripped.find("{")
    end = stripped.rfind("}")
    if start != -1 and end > start:
        parsed = json.loads(stripped[start : end + 1])
        if isinstance(parsed, dict):
            return parsed

    raise ValueError("No valid JSON object found in LLM response")


class LLMAdapter:
    """Executes requests against a primary provider with retry and fallback."""

    def __init__(
        self,
        primary: LLMProvider | None = None,
        fallback: LLMProvider | None = None,
        *,
        max_retries: int = 1,
    ) -> None:
        self.primary = primary
        self.fallback: LLMProvider = fallback or DeterministicFallbackProvider()
        self.max_retries = max(0, max_retries)
        self.total_requests: int = 0
        self.fallback_count: int = 0
        self.total_prompt_tokens: int = 0
        self.total_completion_tokens: int = 0

    def _record_usage(self, response: LLMResponse) -> None:
        self.total_requests += 1
        self.total_prompt_tokens += response.usage.prompt_tokens
        self.total_completion_tokens += response.usage.completion_tokens
        if response.used_fallback:
            self.fallback_count += 1

    def complete(self, request: LLMRequest) -> LLMResponse:
        """Send ``request`` to primary (with retries), falling back on failure."""
        last_error: str | None = None
        if self.primary is not None:
            for _ in range(self.max_retries + 1):
                try:
                    response = self.primary.generate(request)
                    self._record_usage(response)
                    return response
                except Exception as exc:
                    last_error = f"{type(exc).__name__}: {exc}"

        try:
            fb_response = self.fallback.generate(request)
            wrapped = LLMResponse(
                content=fb_response.content,
                model=fb_response.model,
                provider=fb_response.provider,
                usage=fb_response.usage,
                latency_ms=fb_response.latency_ms,
                used_fallback=True,
                error_context=last_error,
            )
            self._record_usage(wrapped)
            return wrapped
        except Exception as exc:
            raise LLMAdapterError(
                f"Primary error ({last_error}); fallback error ({type(exc).__name__}: {exc})"
            ) from exc

    def complete_json(self, request: LLMRequest) -> tuple[dict[str, Any], LLMResponse]:
        """Request completion and parse the returned JSON object."""
        response = self.complete(request)
        try:
            return extract_json_object(response.content), response
        except ValueError:
            if response.used_fallback:
                raise
            fb_response = self.fallback.generate(request)
            wrapped = LLMResponse(
                content=fb_response.content,
                model=fb_response.model,
                provider=fb_response.provider,
                usage=fb_response.usage,
                latency_ms=fb_response.latency_ms,
                used_fallback=True,
                error_context="Primary returned non-JSON output",
            )
            self._record_usage(wrapped)
            return extract_json_object(wrapped.content), wrapped

    def stats(self) -> dict[str, int]:
        """Return cumulative request and token usage counters."""
        return {
            "total_requests": self.total_requests,
            "fallback_count": self.fallback_count,
            "total_prompt_tokens": self.total_prompt_tokens,
            "total_completion_tokens": self.total_completion_tokens,
            "total_tokens": self.total_prompt_tokens + self.total_completion_tokens,
        }
