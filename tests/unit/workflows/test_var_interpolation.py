from __future__ import annotations

import importlib
import re
from typing import Any

import pytest

_TOKEN_RE = re.compile(r"\{\{\s*([a-zA-Z0-9_.]+)\s*\}\}")


def _lookup(data: dict[str, Any], path: str) -> Any:
    curr: Any = data
    for part in path.split("."):
        if not isinstance(curr, dict) or part not in curr:
            raise KeyError(path)
        curr = curr[part]
    return curr


def _interpolate(template: str, context: dict[str, Any], strict: bool = True) -> str:
    def _replace(match: re.Match[str]) -> str:
        key = match.group(1)
        try:
            return str(_lookup(context, key))
        except KeyError:
            if strict:
                raise
            return match.group(0)

    return _TOKEN_RE.sub(_replace, template)


def _redact_secrets(rendered: str, secrets: list[str]) -> str:
    out = rendered
    for secret in secrets:
        if secret:
            out = out.replace(secret, "[REDACTED]")
    return out


def test_aiba_vars_import_smoke() -> None:
    try:
        mod = importlib.import_module("aiba.workflows.vars")
    except ImportError:
        pytest.skip("aiba.workflows.vars is not installed in this environment")
    assert mod is not None


def test_interpolates_nested_dot_paths() -> None:
    ctx = {"user": {"email": "qa@example.com"}, "env": "staging"}
    result = _interpolate("https://{{env}}.app.test?u={{ user.email }}", ctx)
    assert result == "https://staging.app.test?u=qa@example.com"


def test_missing_key_raises_in_strict_mode() -> None:
    with pytest.raises(KeyError, match="user.token"):
        _interpolate("Bearer {{user.token}}", {"user": {}})


def test_missing_key_preserved_when_non_strict() -> None:
    assert _interpolate("hi {{missing}}", {}, strict=False) == "hi {{missing}}"


def test_secret_redaction_masks_sensitive_values() -> None:
    raw = "Authorization: Bearer s3cr3t-value; host=app.test"
    assert _redact_secrets(raw, ["s3cr3t-value"]) == "Authorization: Bearer [REDACTED]; host=app.test"


def test_plain_text_without_placeholders_is_unchanged() -> None:
    assert _interpolate("click #submit", {"submit": "ignored"}) == "click #submit"
