"""URL normalization, selector validation, text processing, and guard utilities."""

from __future__ import annotations

import ipaddress
import re
from collections.abc import Iterable
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

from aiba.core.exceptions import SelectorError, ValidationError

_WHITESPACE_RE = re.compile(r"\s+")
_CSS_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]*$")
_CSS_SPECIAL_RE = re.compile(r"([^A-Za-z0-9_-])")
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")
_DEFAULT_PORTS = {"http": 80, "https": 443, "ws": 80, "wss": 443}


def normalize_whitespace(text: str) -> str:
    """Collapse consecutive whitespace and strip leading/trailing spaces."""
    return _WHITESPACE_RE.sub(" ", text).strip()


def truncate_text(text: str, max_length: int, *, suffix: str = "...") -> str:
    """Truncate ``text`` cleanly to at most ``max_length`` characters."""
    if max_length < 0:
        raise ValidationError("max_length must be non-negative.", context={"max_length": max_length})
    if len(text) <= max_length:
        return text
    if max_length <= len(suffix):
        return suffix[:max_length]
    return text[: max_length - len(suffix)].rstrip() + suffix


def normalize_url(url: str, *, keep_fragment: bool = False, sort_query: bool = True) -> str:
    """Canonicalize scheme, host, default port, query ordering, and fragment."""
    cleaned = url.strip()
    if not cleaned:
        raise ValidationError("URL cannot be empty.")
    parts = urlsplit(cleaned)
    scheme = parts.scheme.lower()
    if not scheme or not parts.netloc:
        raise ValidationError(f"URL must be absolute: {url!r}", context={"url": url})

    hostname = (parts.hostname or "").lower()
    if ":" in hostname and not hostname.startswith("["):
        hostname = f"[{hostname}]"
    port = parts.port
    if port is not None and _DEFAULT_PORTS.get(scheme) == port:
        netloc = hostname
    elif port is not None:
        netloc = f"{hostname}:{port}"
    else:
        netloc = hostname
    if parts.username:
        userinfo = parts.username if parts.password is None else f"{parts.username}:{parts.password}"
        netloc = f"{userinfo}@{netloc}"

    path = parts.path or "/"
    query = parts.query
    if query and sort_query:
        query = urlencode(sorted(parse_qsl(query, keep_blank_values=True)), doseq=True)
    fragment = parts.fragment if keep_fragment else ""
    return urlunsplit((scheme, netloc, path, query, fragment))


def validate_url(
    url: str,
    *,
    allowed_schemes: Iterable[str] = ("http", "https"),
    block_private_hosts: bool = False,
) -> str:
    """Validate URL syntax, allowed scheme, and optional private-network restrictions."""
    normalized = normalize_url(url)
    parts = urlsplit(normalized)
    schemes = {scheme.lower() for scheme in allowed_schemes}
    if parts.scheme not in schemes:
        raise ValidationError(
            f"Disallowed URL scheme: {parts.scheme!r}",
            context={"url": url, "allowed_schemes": sorted(schemes)},
        )
    if block_private_hosts and parts.hostname:
        host = parts.hostname.lower().strip("[]")
        if host == "localhost" or host.endswith(".localhost"):
            raise ValidationError(
                f"Localhost URLs are blocked: {url!r}",
                context={"host": host},
            )
        try:
            addr = ipaddress.ip_address(host)
        except ValueError:
            addr = None
        if addr is not None and (addr.is_private or addr.is_loopback or addr.is_link_local):
            raise ValidationError(
                f"Private or loopback IP URLs are blocked: {url!r}",
                context={"host": host},
            )
    return normalized


def resolve_url(base_url: str, href: str) -> str:
    """Resolve a relative ``href`` against ``base_url``."""
    return urljoin(base_url, href.strip())


def extract_origin(url: str) -> str:
    """Return ``scheme://host[:port]`` origin for an absolute URL."""
    parts = urlsplit(normalize_url(url))
    return f"{parts.scheme}://{parts.netloc}"


def is_same_origin(url_a: str, url_b: str) -> bool:
    """Return whether two absolute URLs share the exact same origin."""
    try:
        return extract_origin(url_a) == extract_origin(url_b)
    except ValidationError:
        return False


def escape_css_identifier(value: str) -> str:
    """Escape an identifier so it is safe to embed inside CSS selectors."""
    if not value:
        return ""
    escaped = _CSS_SPECIAL_RE.sub(r"\\\1", value)
    if escaped[0].isdigit():
        return f"\\3{escaped[0]} {escaped[1:]}"
    return escaped


def is_valid_css_identifier(value: str) -> bool:
    """Return whether ``value`` is a simple unescaped CSS identifier."""
    return bool(_CSS_IDENT_RE.match(value))


def escape_xpath_literal(value: str) -> str:
    """Safely quote an arbitrary string as an XPath 1.0 string literal."""
    if "'" not in value:
        return f"'{value}'"
    if '"' not in value:
        return f'"{value}"'
    segments = value.split("'")
    parts: list[str] = []
    for index, segment in enumerate(segments):
        if segment:
            parts.append(f"'{segment}'")
        if index < len(segments) - 1:
            parts.append('"\'"')
    return f"concat({', '.join(parts)})"


def validate_selector(selector: str, *, kind: str = "auto") -> str:
    """Check selector non-emptiness and balanced brackets/quotes."""
    cleaned = selector.strip()
    if not cleaned:
        raise SelectorError("Selector cannot be empty.")
    if _CONTROL_CHARS_RE.search(cleaned):
        raise SelectorError(
            "Selector contains invalid control characters.",
            context={"selector": selector},
        )
    if kind == "xpath" and not cleaned.startswith(("/", "(", ".")):
        raise SelectorError(
            f"Invalid XPath selector prefix: {cleaned!r}",
            context={"selector": cleaned},
        )
    quote: str | None = None
    square_depth = 0
    paren_depth = 0
    escaped = False
    for char in cleaned:
        if escaped:
            escaped = False
            continue
        if char == "\\":
            escaped = True
            continue
        if quote is not None:
            if char == quote:
                quote = None
            continue
        if char in {"'", '"'}:
            quote = char
        elif char == "[":
            square_depth += 1
        elif char == "]":
            square_depth -= 1
        elif char == "(":
            paren_depth += 1
        elif char == ")":
            paren_depth -= 1
        if square_depth < 0 or paren_depth < 0:
            raise SelectorError(
                f"Unbalanced brackets in selector: {cleaned!r}",
                context={"selector": cleaned},
            )
    if quote is not None or square_depth != 0 or paren_depth != 0:
        raise SelectorError(
            f"Unclosed quote or bracket in selector: {cleaned!r}",
            context={"selector": cleaned},
        )
    return cleaned


def detect_selector_kind(selector: str) -> str:
    """Infer whether ``selector`` is ``xpath`` or ``css``."""
    stripped = selector.strip()
    if stripped.startswith(("/", "(//", "(/", "./", ".//")):
        return "xpath"
    return "css"


def clamp(value: float, low: float, high: float) -> float:
    """Clamp ``value`` into the inclusive range ``[low, high]``."""
    return max(low, min(high, value))


def require_non_empty(value: str, field_name: str) -> str:
    """Ensure ``value`` contains non-whitespace characters and return it stripped."""
    cleaned = value.strip()
    if not cleaned:
        raise ValidationError(
            f"{field_name} must be a non-empty string.",
            context={"field": field_name},
        )
    return cleaned
