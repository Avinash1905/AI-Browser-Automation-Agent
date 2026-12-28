"""Configurable PII and credential redactor for workflow execution trace logs."""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import re
from typing import Any, Callable, Sequence


@dataclass(frozen=True, slots=True)
class RedactionRule:
    """Regex-backed redaction rule with optional predicate validation."""

    name: str
    pattern: re.Pattern[str]
    placeholder: str
    validator: Callable[[str], bool] | None = None


@dataclass(slots=True)
class RedactionStats:
    """Counts of redacted values grouped by rule or sensitive key name."""

    total: int = 0
    by_rule: dict[str, int] = field(default_factory=dict)

    def record(self, rule_name: str) -> None:
        """Increment counters for a single redaction hit."""
        self.total += 1
        self.by_rule[rule_name] = self.by_rule.get(rule_name, 0) + 1


def _luhn_valid(candidate: str) -> bool:
    """Validate candidate payment-card digits using the Luhn checksum."""
    digits = [int(ch) for ch in candidate if ch.isdigit()]
    if not (13 <= len(digits) <= 19):
        return False
    checksum = 0
    parity = len(digits) % 2
    for idx, digit in enumerate(digits):
        if idx % 2 == parity:
            digit *= 2
            if digit > 9:
                digit -= 9
        checksum += digit
    return checksum % 10 == 0


DEFAULT_SENSITIVE_KEYS: frozenset[str] = frozenset(
    {
        "password",
        "passwd",
        "secret",
        "api_key",
        "apikey",
        "access_token",
        "refresh_token",
        "authorization",
        "cookie",
        "set-cookie",
        "x-api-key",
        "client_secret",
        "credit_card",
        "ssn",
    }
)


def default_rules() -> tuple[RedactionRule, ...]:
    """Return built-in PII and credential detection rules."""
    return (
        RedactionRule(
            name="jwt",
            pattern=re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{6,}\b"),
            placeholder="[REDACTED:JWT]",
        ),
        RedactionRule(
            name="bearer_token",
            pattern=re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]{12,}=*"),
            placeholder="Bearer [REDACTED:TOKEN]",
        ),
        RedactionRule(
            name="api_key_prefix",
            pattern=re.compile(r"\b(?:sk|pk|ghp|gho|xox[baprs])[-_][A-Za-z0-9_-]{12,}\b"),
            placeholder="[REDACTED:API_KEY]",
        ),
        RedactionRule(
            name="email",
            pattern=re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
            placeholder="[REDACTED:EMAIL]",
        ),
        RedactionRule(
            name="ssn",
            pattern=re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
            placeholder="[REDACTED:SSN]",
        ),
        RedactionRule(
            name="credit_card",
            pattern=re.compile(r"\b(?:\d[ -]?){13,18}\d\b"),
            placeholder="[REDACTED:CARD]",
            validator=_luhn_valid,
        ),
        RedactionRule(
            name="phone",
            pattern=re.compile(
                r"(?<!\w)(?:\+?1[-.\s]?)?\(?\d{3}\)?[-.\s]\d{3}[-.\s]\d{4}(?!\w)"
            ),
            placeholder="[REDACTED:PHONE]",
        ),
    )


class TraceRedactor:
    """Scrubs sensitive values from trace text and nested JSON-like structures."""

    def __init__(
        self,
        rules: Sequence[RedactionRule] | None = None,
        *,
        sensitive_keys: frozenset[str] = DEFAULT_SENSITIVE_KEYS,
        deterministic_hash: bool = False,
        hash_salt: str = "",
    ) -> None:
        self.rules: tuple[RedactionRule, ...] = (
            tuple(rules) if rules is not None else default_rules()
        )
        self.sensitive_keys = frozenset(k.lower() for k in sensitive_keys)
        self.deterministic_hash = deterministic_hash
        self.hash_salt = hash_salt

    def _format_replacement(self, rule_name: str, placeholder: str, raw: str) -> str:
        if not self.deterministic_hash:
            return placeholder
        digest = hashlib.sha256(f"{self.hash_salt}:{raw}".encode("utf-8")).hexdigest()[:8]
        return f"[REDACTED:{rule_name.upper()}:{digest}]"

    def redact_text(self, text: str, stats: RedactionStats | None = None) -> str:
        """Apply all configured regex rules to ``text``."""
        output = text
        for rule in self.rules:
            def _sub(match: re.Match[str], r: RedactionRule = rule) -> str:
                raw = match.group(0)
                if r.validator is not None and not r.validator(raw):
                    return raw
                if stats is not None:
                    stats.record(r.name)
                return self._format_replacement(r.name, r.placeholder, raw)

            output = rule.pattern.sub(_sub, output)
        return output

    def redact_record(self, data: Any, stats: RedactionStats | None = None) -> Any:
        """Recursively redact sensitive keys and string values inside ``data``."""
        if isinstance(data, str):
            return self.redact_text(data, stats=stats)
        if isinstance(data, dict):
            cleaned: dict[Any, Any] = {}
            for key, value in data.items():
                key_str = str(key).lower()
                if key_str in self.sensitive_keys:
                    if stats is not None:
                        stats.record(f"key:{key_str}")
                    cleaned[key] = self._format_replacement(
                        key_str, "[REDACTED:SECRET]", str(value)
                    )
                else:
                    cleaned[key] = self.redact_record(value, stats=stats)
            return cleaned
        if isinstance(data, list):
            return [self.redact_record(item, stats=stats) for item in data]
        if isinstance(data, tuple):
            return tuple(self.redact_record(item, stats=stats) for item in data)
        return data

    def redact_with_report(self, data: Any) -> tuple[Any, RedactionStats]:
        """Redact ``data`` and return both the sanitized copy and hit statistics."""
        stats = RedactionStats()
        return self.redact_record(data, stats=stats), stats
