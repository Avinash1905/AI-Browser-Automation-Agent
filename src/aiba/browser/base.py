"""Core browser driver protocol, session base, and domain types."""

from __future__ import annotations

import enum
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol, runtime_checkable


class SessionState(str, enum.Enum):
    """Lifecycle states for a browser automation session."""

    CREATED = "created"
    STARTING = "starting"
    READY = "ready"
    BUSY = "busy"
    CLOSING = "closing"
    CLOSED = "closed"
    FAILED = "failed"


class BrowserError(RuntimeError):
    """Base exception for browser driver and session errors."""

    def __init__(self, message: str, *, code: str = "BROWSER_ERROR", details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.details: dict[str, Any] = details or {}


class SessionStateError(BrowserError):
    """Raised when an operation is attempted in an invalid session state."""

    def __init__(self, message: str, *, current_state: SessionState, expected: tuple[SessionState, ...]) -> None:
        super().__init__(
            message,
            code="INVALID_SESSION_STATE",
            details={"current_state": current_state.value, "expected": [s.value for s in expected]},
        )


class NavigationError(BrowserError):
    """Raised when page navigation fails or returns an invalid target."""

    def __init__(self, message: str, *, url: str = "") -> None:
        super().__init__(message, code="NAVIGATION_ERROR", details={"url": url})


class ElementNotFoundError(BrowserError):
    """Raised when a DOM selector cannot be resolved."""

    def __init__(self, selector: str, *, timeout_ms: int | None = None) -> None:
        super().__init__(
            f"Element not found for selector: {selector}",
            code="ELEMENT_NOT_FOUND",
            details={"selector": selector, "timeout_ms": timeout_ms},
        )


class TimeoutError(BrowserError):  # noqa: A001
    """Raised when a browser operation exceeds its configured timeout."""

    def __init__(self, operation: str, timeout_ms: int) -> None:
        super().__init__(
            f"Operation '{operation}' timed out after {timeout_ms}ms",
            code="TIMEOUT",
            details={"operation": operation, "timeout_ms": timeout_ms},
        )


@dataclass(slots=True)
class BrowserConfig:
    """Configuration options used to initialize a browser driver."""

    browser_type: Literal["chromium", "firefox", "webkit"] = "chromium"
    headless: bool = True
    viewport_width: int = 1280
    viewport_height: int = 720
    user_agent: str | None = None
    locale: str = "en-US"
    timezone_id: str = "UTC"
    default_timeout_ms: int = 30_000
    navigation_timeout_ms: int = 45_000
    proxy_url: str | None = None
    ignore_https_errors: bool = False
    extra_args: tuple[str, ...] = ()
    env: dict[str, str] = field(default_factory=dict)

    def validate(self) -> None:
        """Validate configuration bounds and invariants."""
        if self.viewport_width <= 0 or self.viewport_height <= 0:
            raise ValueError("Viewport dimensions must be positive integers.")
        if self.default_timeout_ms <= 0 or self.navigation_timeout_ms <= 0:
            raise ValueError("Timeouts must be positive integers in milliseconds.")


@dataclass(slots=True)
class NavigationOptions:
    """Options controlling navigation completion behavior."""

    wait_until: Literal["commit", "domcontentloaded", "load", "networkidle"] = "load"
    timeout_ms: int | None = None
    referer: str | None = None


@dataclass(slots=True)
class ScreenshotOptions:
    """Options controlling page or element screenshots."""

    full_page: bool = False
    image_format: Literal["png", "jpeg"] = "png"
    quality: int | None = None
    selector: str | None = None

    def validate(self) -> None:
        if self.image_format == "png" and self.quality is not None:
            raise ValueError("Screenshot quality is only valid for JPEG format.")
        if self.quality is not None and not (0 <= self.quality <= 100):
            raise ValueError("JPEG quality must be between 0 and 100.")


@dataclass(slots=True)
class ElementInfo:
    """Serializable summary of a DOM element."""

    selector: str
    tag: str
    text: str = ""
    attributes: dict[str, str] = field(default_factory=dict)
    visible: bool = True
    enabled: bool = True
    bounding_box: dict[str, float] | None = None

    def get_attr(self, name: str, default: str | None = None) -> str | None:
        return self.attributes.get(name, default)


@dataclass(slots=True)
class PageSnapshot:
    """Captured state of the active browser page."""

    url: str
    title: str
    html: str
    timestamp: float = field(default_factory=time.time)
    status_code: int | None = None
    headers: dict[str, str] = field(default_factory=dict)
    elements: list[ElementInfo] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


@runtime_checkable
class BrowserDriver(Protocol):
    """Protocol implemented by all browser automation drivers."""

    async def start(self, config: BrowserConfig) -> None: ...
    async def stop(self) -> None: ...
    async def navigate(self, url: str, options: NavigationOptions | None = None) -> PageSnapshot: ...
    async def current_url(self) -> str: ...
    async def title(self) -> str: ...
    async def content(self) -> str: ...
    async def snapshot(self) -> PageSnapshot: ...
    async def query_selector(self, selector: str) -> ElementInfo | None: ...
    async def query_selector_all(self, selector: str) -> list[ElementInfo]: ...
    async def click(self, selector: str, *, timeout_ms: int | None = None) -> None: ...
    async def fill(self, selector: str, value: str, *, timeout_ms: int | None = None) -> None: ...
    async def press(self, key: str, *, selector: str | None = None) -> None: ...
    async def evaluate(self, script: str, arg: Any = None) -> Any: ...
    async def screenshot(self, options: ScreenshotOptions | None = None) -> bytes: ...


class BrowserSession:
    """State-managed session wrapper around a :class:`BrowserDriver`."""

    def __init__(
        self,
        driver: BrowserDriver,
        config: BrowserConfig | None = None,
        *,
        session_id: str | None = None,
    ) -> None:
        self.driver = driver
        self.config = config or BrowserConfig()
        self.config.validate()
        self.session_id = session_id or f"sess_{uuid.uuid4().hex[:12]}"
        self._state = SessionState.CREATED
        self._created_at = time.time()
        self._started_at: float | None = None
        self._closed_at: float | None = None
        self._error: Exception | None = None
        self._metadata: dict[str, Any] = {}

    @property
    def state(self) -> SessionState:
        return self._state

    @property
    def is_ready(self) -> bool:
        return self._state == SessionState.READY

    @property
    def elapsed_seconds(self) -> float:
        if self._started_at is None:
            return 0.0
        end = self._closed_at if self._closed_at is not None else time.time()
        return max(0.0, end - self._started_at)

    @property
    def metadata(self) -> dict[str, Any]:
        return self._metadata

    def require_state(self, *allowed: SessionState) -> None:
        if self._state not in allowed:
            raise SessionStateError(
                f"Session '{self.session_id}' is in state '{self._state.value}'",
                current_state=self._state,
                expected=allowed,
            )

    async def start(self) -> BrowserSession:
        self.require_state(SessionState.CREATED)
        self._state = SessionState.STARTING
        try:
            await self.driver.start(self.config)
        except Exception as exc:
            self._error = exc
            self._state = SessionState.FAILED
            raise
        self._started_at = time.time()
        self._state = SessionState.READY
        return self

    async def close(self) -> None:
        if self._state in (SessionState.CLOSED, SessionState.CLOSING):
            return
        self._state = SessionState.CLOSING
        try:
            await self.driver.stop()
        finally:
            self._closed_at = time.time()
            self._state = SessionState.CLOSED

    async def __aenter__(self) -> BrowserSession:
        return await self.start()

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        await self.close()

    def summary(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "state": self._state.value,
            "browser_type": self.config.browser_type,
            "headless": self.config.headless,
            "created_at": self._created_at,
            "started_at": self._started_at,
            "closed_at": self._closed_at,
            "elapsed_seconds": round(self.elapsed_seconds, 4),
            "error": str(self._error) if self._error else None,
        }
