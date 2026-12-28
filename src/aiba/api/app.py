"""FastAPI application factory with stdlib fallback for ``aiba``."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Any

from aiba import __version__, get_package_info
from aiba.api.middleware import (
    CorsConfig,
    InMemoryRateLimiter,
    SecurityHeaders,
    build_error_payload,
    register_middleware,
)
from aiba.core.exceptions import AibaError

try:  # pragma: no cover - optional dependency
    from fastapi import FastAPI, Request
    from fastapi.responses import JSONResponse

    FASTAPI_AVAILABLE = True
except ImportError:  # pragma: no cover - default stdlib path
    FastAPI = None  # type: ignore[assignment,misc]
    Request = Any  # type: ignore[assignment,misc]
    JSONResponse = None  # type: ignore[assignment,misc]
    FASTAPI_AVAILABLE = False


@dataclass(slots=True)
class AppConfig:
    """Configuration for the ``aiba`` HTTP API server."""

    title: str = "AI Browser Automation Agent API"
    version: str = __version__
    debug: bool = False
    enable_rate_limit: bool = True
    rate_limit_requests: int = 120
    rate_limit_window_seconds: float = 60.0
    cors: CorsConfig = field(default_factory=CorsConfig)
    security_headers: SecurityHeaders = field(default_factory=SecurityHeaders)
    api_prefix: str = "/api/v1"


class InMemoryStore:
    """Thread-safe in-memory state store shared across API routers."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.sessions: dict[str, dict[str, Any]] = {}
        self.tasks: dict[str, dict[str, Any]] = {}
        self.traces: dict[str, list[dict[str, Any]]] = {}
        self.workflows: dict[str, dict[str, Any]] = {}
        self.workflow_runs: dict[str, dict[str, Any]] = {}
        self.extractions: dict[str, dict[str, Any]] = {}
        self.approvals: dict[str, dict[str, Any]] = {}
        self.locator_health: list[dict[str, Any]] = []
        self.started_at: float = time.time()

    @property
    def lock(self) -> threading.RLock:
        return self._lock

    def stats(self) -> dict[str, Any]:
        """Return lightweight counts for health/readiness endpoints."""
        with self._lock:
            return {
                "sessions": len(self.sessions),
                "tasks": len(self.tasks),
                "workflows": len(self.workflows),
                "workflow_runs": len(self.workflow_runs),
                "extractions": len(self.extractions),
                "pending_approvals": sum(
                    1 for item in self.approvals.values() if item.get("status") == "pending"
                ),
                "uptime_seconds": round(max(0.0, time.time() - self.started_at), 3),
            }


class FallbackApp:
    """Lightweight placeholder app returned when ``fastapi`` is unavailable."""

    def __init__(self, config: AppConfig, store: InMemoryStore) -> None:
        self.config = config
        self.title = config.title
        self.version = config.version
        self.debug = config.debug
        self.state = type("AppState", (), {"store": store, "config": config})()
        self.routes: list[str] = ["/health", "/ready", f"{config.api_prefix}/meta"]
        self.fastapi_available = False

    def handle_health(self) -> dict[str, Any]:
        return {
            "status": "ok",
            "service": "aiba",
            "version": self.config.version,
            "fastapi_available": False,
        }

    def handle_ready(self) -> dict[str, Any]:
        return {
            "status": "ready",
            "service": "aiba",
            "stats": self.state.store.stats(),
        }

    def handle_meta(self) -> dict[str, Any]:
        info = get_package_info()
        return {
            "name": info.name,
            "version": info.version,
            "description": info.description,
            "fastapi_available": False,
            "routes": list(self.routes),
        }


def _mount_optional_routers(app: Any, config: AppConfig) -> None:
    """Attach session, task, workflow, and extraction routers if present."""
    for module_name in ("aiba.api.routes_sessions", "aiba.api.routes_workflows"):
        try:
            module = __import__(module_name, fromlist=["create_router"])
        except ImportError:
            continue
        factory = getattr(module, "create_router", None)
        if callable(factory):
            router = factory(store=app.state.store, prefix=config.api_prefix)
            if router is not None:
                app.include_router(router)


def create_app(
    config: AppConfig | None = None,
    store: InMemoryStore | None = None,
) -> Any:
    """Create and configure the ``aiba`` FastAPI application (or ``FallbackApp``)."""
    cfg = config or AppConfig()
    state_store = store or InMemoryStore()

    if not FASTAPI_AVAILABLE:
        return FallbackApp(cfg, state_store)

    app = FastAPI(
        title=cfg.title,
        version=cfg.version,
        debug=cfg.debug,
        docs_url="/docs",
        redoc_url="/redoc",
    )
    app.state.store = state_store
    app.state.config = cfg

    limiter = (
        InMemoryRateLimiter(
            max_requests=cfg.rate_limit_requests,
            window_seconds=cfg.rate_limit_window_seconds,
        )
        if cfg.enable_rate_limit
        else None
    )
    register_middleware(
        app,
        cors=cfg.cors,
        security_headers=cfg.security_headers,
        rate_limiter=limiter,
    )

    @app.exception_handler(AibaError)
    async def _handle_aiba_error(request: Request, exc: AibaError) -> Any:
        request_id = getattr(request.state, "request_id", None)
        status_code = 400
        if "NOT_FOUND" in exc.code.value:
            status_code = 404
        elif exc.code.value == "AIBA_TIMEOUT":
            status_code = 504
        elif exc.code.value == "AIBA_CIRCUIT_OPEN":
            status_code = 503
        return JSONResponse(
            status_code=status_code,
            content=build_error_payload(
                code=exc.code.value,
                message=exc.message,
                request_id=request_id,
                details=exc.context,
            ),
        )

    @app.exception_handler(KeyError)
    async def _handle_key_error(request: Request, exc: KeyError) -> Any:
        request_id = getattr(request.state, "request_id", None)
        return JSONResponse(
            status_code=404,
            content=build_error_payload(
                code="NOT_FOUND",
                message=str(exc),
                request_id=request_id,
            ),
        )

    @app.exception_handler(ValueError)
    async def _handle_value_error(request: Request, exc: ValueError) -> Any:
        request_id = getattr(request.state, "request_id", None)
        return JSONResponse(
            status_code=422,
            content=build_error_payload(
                code="VALIDATION_ERROR",
                message=str(exc),
                request_id=request_id,
            ),
        )

    @app.get("/health", tags=["system"])
    async def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "service": "aiba",
            "version": cfg.version,
            "fastapi_available": True,
        }

    @app.get("/ready", tags=["system"])
    async def ready() -> dict[str, Any]:
        return {
            "status": "ready",
            "service": "aiba",
            "stats": state_store.stats(),
        }

    @app.get(f"{cfg.api_prefix}/meta", tags=["system"])
    async def meta() -> dict[str, Any]:
        info = get_package_info()
        return {
            "name": info.name,
            "version": info.version,
            "description": info.description,
            "fastapi_available": True,
            "stats": state_store.stats(),
        }

    _mount_optional_routers(app, cfg)
    return app
