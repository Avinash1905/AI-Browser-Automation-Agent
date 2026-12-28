"""HTTP API package for the AI Browser Automation Agent (``aiba``)."""

from __future__ import annotations

from aiba.api.app import (
    FASTAPI_AVAILABLE,
    AppConfig,
    FallbackApp,
    InMemoryStore,
    create_app,
)
from aiba.api.middleware import (
    CorsConfig,
    InMemoryRateLimiter,
    RequestLogEntry,
    SecurityHeaders,
    build_error_payload,
    generate_request_id,
    register_middleware,
    sanitize_header_value,
)

__all__ = [
    "FASTAPI_AVAILABLE",
    "AppConfig",
    "CorsConfig",
    "FallbackApp",
    "InMemoryRateLimiter",
    "InMemoryStore",
    "RequestLogEntry",
    "SecurityHeaders",
    "build_error_payload",
    "create_app",
    "generate_request_id",
    "register_middleware",
    "sanitize_header_value",
]
