"""Framework-agnostic HTTP middleware utilities and optional FastAPI wiring."""

from __future__ import annotations

import logging
import re
import threading
import time
import uuid
from collections import defaultdict, deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

try:  # pragma: no cover - optional dependency
    from fastapi import Request
    from fastapi.middleware.cors import CORSMiddleware
    from fastapi.responses import JSONResponse
    from starlette.middleware.base import BaseHTTPMiddleware

    MIDDLEWARE_FASTAPI_AVAILABLE = True
except ImportError:  # pragma: no cover - default stdlib path
    Request = Any  # type: ignore[assignment,misc]
    CORSMiddleware = None  # type: ignore[assignment,misc]
    JSONResponse = None  # type: ignore[assignment,misc]
    BaseHTTPMiddleware = object  # type: ignore[assignment,misc]
    MIDDLEWARE_FASTAPI_AVAILABLE = False

logger = logging.getLogger("aiba.api")

_CONTROL_CHAR_RE = re.compile(r"[\r\n\x00-\x1f\x7f]")
REQUEST_ID_HEADER = "X-Request-ID"


def generate_request_id() -> str:
    """Return a compact random request correlation ID."""
    return f"req_{uuid.uuid4().hex[:16]}"


def sanitize_header_value(value: str, *, max_length: int = 128) -> str:
    """Strip control characters and truncate an untrusted HTTP header value."""
    cleaned = _CONTROL_CHAR_RE.sub("", value).strip()
    return cleaned[:max_length]


@dataclass(frozen=True, slots=True)
class SecurityHeaders:
    """Default hardened HTTP security response headers."""

    x_content_type_options: str = "nosniff"
    x_frame_options: str = "DENY"
    referrer_policy: str = "strict-origin-when-cross-origin"
    cache_control: str = "no-store"
    content_security_policy: str = "default-src 'self'"
    permissions_policy: str = "geolocation=(), microphone=(), camera=()"

    def as_dict(self) -> dict[str, str]:
        """Return header mappings suitable for attaching to HTTP responses."""
        return {
            "X-Content-Type-Options": self.x_content_type_options,
            "X-Frame-Options": self.x_frame_options,
            "Referrer-Policy": self.referrer_policy,
            "Cache-Control": self.cache_control,
            "Content-Security-Policy": self.content_security_policy,
            "Permissions-Policy": self.permissions_policy,
        }


@dataclass(frozen=True, slots=True)
class CorsConfig:
    """CORS middleware configuration."""

    allow_origins: tuple[str, ...] = ("http://localhost:5173", "http://127.0.0.1:5173")
    allow_methods: tuple[str, ...] = ("GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS")
    allow_headers: tuple[str, ...] = ("Authorization", "Content-Type", REQUEST_ID_HEADER)
    allow_credentials: bool = False
    expose_headers: tuple[str, ...] = (REQUEST_ID_HEADER,)


@dataclass(frozen=True, slots=True)
class RequestLogEntry:
    """Structured access log record emitted per API request."""

    request_id: str
    method: str
    path: str
    status_code: int
    duration_ms: float
    client_ip: str = "unknown"
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "request_id": self.request_id,
            "method": self.method,
            "path": self.path,
            "status_code": self.status_code,
            "duration_ms": round(self.duration_ms, 3),
            "client_ip": self.client_ip,
            **self.metadata,
        }


class InMemoryRateLimiter:
    """Thread-safe sliding-window per-client rate limiter."""

    def __init__(
        self,
        *,
        max_requests: int = 120,
        window_seconds: float = 60.0,
        clock: Callable[[], float] | None = None,
    ) -> None:
        if max_requests <= 0:
            raise ValueError("max_requests must be positive.")
        if window_seconds <= 0:
            raise ValueError("window_seconds must be positive.")
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._clock = clock or time.monotonic
        self._buckets: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, client_key: str) -> tuple[bool, int]:
        """Record a hit for ``client_key`` and return ``(allowed, remaining)``."""
        now = self._clock()
        cutoff = now - self.window_seconds
        with self._lock:
            bucket = self._buckets[client_key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self.max_requests:
                return False, 0
            bucket.append(now)
            return True, self.max_requests - len(bucket)

    def reset(self, client_key: str | None = None) -> None:
        """Clear tracked timestamps for one client or all clients."""
        with self._lock:
            if client_key is None:
                self._buckets.clear()
            else:
                self._buckets.pop(client_key, None)


def build_error_payload(
    *,
    code: str,
    message: str,
    request_id: str | None = None,
    details: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a consistent JSON error envelope for HTTP responses."""
    payload: dict[str, Any] = {
        "error": {
            "code": code,
            "message": message,
            "details": dict(details) if details else {},
        }
    }
    if request_id:
        payload["request_id"] = request_id
    return payload


def register_middleware(
    app: Any,
    *,
    cors: CorsConfig | None = None,
    security_headers: SecurityHeaders | None = None,
    rate_limiter: InMemoryRateLimiter | None = None,
) -> bool:
    """Register CORS, request-ID, security header, logging, and rate-limit middleware.

    Returns ``True`` when FastAPI/Starlette middleware was registered, or
    ``False`` when running without optional FastAPI dependencies.
    """
    if not MIDDLEWARE_FASTAPI_AVAILABLE or not hasattr(app, "add_middleware"):
        return False

    cors_cfg = cors or CorsConfig()
    sec_headers = security_headers or SecurityHeaders()

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(cors_cfg.allow_origins),
        allow_methods=list(cors_cfg.allow_methods),
        allow_headers=list(cors_cfg.allow_headers),
        allow_credentials=cors_cfg.allow_credentials,
        expose_headers=list(cors_cfg.expose_headers),
    )

    class _AibaHttpMiddleware(BaseHTTPMiddleware):  # type: ignore[misc,valid-type]
        async def dispatch(self, request: Request, call_next: Any) -> Any:
            incoming_id = request.headers.get(REQUEST_ID_HEADER, "")
            request_id = sanitize_header_value(incoming_id) or generate_request_id()
            request.state.request_id = request_id
            client_ip = request.client.host if request.client else "unknown"
            started = time.perf_counter()

            if rate_limiter is not None and request.url.path not in {"/health", "/ready"}:
                allowed, remaining = rate_limiter.allow(client_ip)
                if not allowed:
                    resp = JSONResponse(
                        status_code=429,
                        content=build_error_payload(
                            code="RATE_LIMITED",
                            message="Too many requests. Please retry shortly.",
                            request_id=request_id,
                        ),
                    )
                    resp.headers[REQUEST_ID_HEADER] = request_id
                    resp.headers["X-RateLimit-Remaining"] = "0"
                    for name, value in sec_headers.as_dict().items():
                        resp.headers.setdefault(name, value)
                    return resp
                request.state.rate_limit_remaining = remaining

            response = await call_next(request)
            duration_ms = (time.perf_counter() - started) * 1000.0
            response.headers[REQUEST_ID_HEADER] = request_id
            remaining_attr = getattr(request.state, "rate_limit_remaining", None)
            if remaining_attr is not None:
                response.headers["X-RateLimit-Remaining"] = str(remaining_attr)
            for name, value in sec_headers.as_dict().items():
                response.headers.setdefault(name, value)

            entry = RequestLogEntry(
                request_id=request_id,
                method=request.method,
                path=request.url.path,
                status_code=response.status_code,
                duration_ms=duration_ms,
                client_ip=client_ip,
            )
            logger.info("http_request %s", entry.to_dict())
            return response

    app.add_middleware(_AibaHttpMiddleware)
    return True
