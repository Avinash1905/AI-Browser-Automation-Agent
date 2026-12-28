"""Chrome DevTools Protocol (CDP) message codec and transport helpers."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from aiba.browser.base import BrowserError

try:
    import websockets  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - optional dependency
    websockets = None  # type: ignore[assignment]


class CDPError(BrowserError):
    """Raised when a CDP command fails or returns an invalid frame."""

    def __init__(self, message: str, *, error_code: int | None = None, data: Any = None) -> None:
        super().__init__(
            message,
            code="CDP_ERROR",
            details={"cdp_code": error_code, "data": data},
        )
        self.error_code = error_code
        self.data = data


@dataclass(slots=True)
class CDPCommand:
    """Outgoing CDP JSON-RPC command frame."""

    id: int
    method: str
    params: dict[str, Any] = field(default_factory=dict)
    session_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"id": self.id, "method": self.method}
        if self.params:
            payload["params"] = self.params
        if self.session_id is not None:
            payload["sessionId"] = self.session_id
        return payload

    def encode(self) -> str:
        return json.dumps(self.to_dict(), separators=(",", ":"), ensure_ascii=False)


@dataclass(slots=True)
class CDPResponse:
    """Incoming CDP response correlated to a command ID."""

    id: int
    result: dict[str, Any] = field(default_factory=dict)
    error: dict[str, Any] | None = None
    session_id: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None

    def raise_for_error(self) -> dict[str, Any]:
        if self.error is not None:
            raise CDPError(
                str(self.error.get("message", "Unknown CDP error")),
                error_code=self.error.get("code"),
                data=self.error.get("data"),
            )
        return self.result


@dataclass(slots=True)
class CDPEvent:
    """Incoming asynchronous CDP protocol event."""

    method: str
    params: dict[str, Any] = field(default_factory=dict)
    session_id: str | None = None
    received_at: float = field(default_factory=time.time)


class CDPCodec:
    """Stateless encoder/decoder for CDP JSON messages."""

    @staticmethod
    def encode_command(command: CDPCommand) -> str:
        if not command.method or "." not in command.method:
            raise CDPError(f"Invalid CDP method name: {command.method!r}")
        if command.id <= 0:
            raise CDPError(f"CDP command id must be positive, got {command.id}")
        return command.encode()

    @staticmethod
    def decode_message(raw: str | bytes) -> CDPResponse | CDPEvent:
        try:
            text = raw.decode("utf-8") if isinstance(raw, bytes) else raw
            payload = json.loads(text)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise CDPError(f"Malformed CDP JSON frame: {exc}") from exc

        if not isinstance(payload, dict):
            raise CDPError("CDP message must decode to a JSON object.")

        session_id = payload.get("sessionId")
        if "id" in payload:
            msg_id = payload["id"]
            if not isinstance(msg_id, int):
                raise CDPError(f"CDP response id must be an integer, got {type(msg_id).__name__}")
            result = payload.get("result") or {}
            if not isinstance(result, dict):
                raise CDPError("CDP response result must be a JSON object.")
            error = payload.get("error")
            if error is not None and not isinstance(error, dict):
                raise CDPError("CDP response error must be a JSON object.")
            return CDPResponse(id=msg_id, result=result, error=error, session_id=session_id)

        method = payload.get("method")
        if not isinstance(method, str) or not method:
            raise CDPError("CDP event frame missing non-empty 'method' string.")
        params = payload.get("params") or {}
        if not isinstance(params, dict):
            raise CDPError("CDP event params must be a JSON object.")
        return CDPEvent(method=method, params=params, session_id=session_id)


EventHandler = Callable[[CDPEvent], None]


class CDPMessageBus:
    """Tracks pending CDP commands, correlates responses, and fans out events."""

    def __init__(self, codec: CDPCodec | None = None) -> None:
        self.codec = codec or CDPCodec()
        self._next_id = 0
        self._pending: dict[int, asyncio.Future[CDPResponse]] = {}
        self._listeners: dict[str, list[EventHandler]] = {}
        self._history: list[CDPEvent] = []
        self._max_history = 200

    def next_command_id(self) -> int:
        self._next_id += 1
        return self._next_id

    def build_command(
        self,
        method: str,
        params: dict[str, Any] | None = None,
        *,
        session_id: str | None = None,
    ) -> tuple[CDPCommand, str]:
        cmd = CDPCommand(
            id=self.next_command_id(),
            method=method,
            params=params or {},
            session_id=session_id,
        )
        return cmd, self.codec.encode_command(cmd)

    def register_pending(self, command_id: int) -> asyncio.Future[CDPResponse]:
        loop = asyncio.get_running_loop()
        future: asyncio.Future[CDPResponse] = loop.create_future()
        self._pending[command_id] = future
        return future

    def on(self, event_method: str, handler: EventHandler) -> None:
        self._listeners.setdefault(event_method, []).append(handler)

    def off(self, event_method: str, handler: EventHandler) -> None:
        handlers = self._listeners.get(event_method, [])
        if handler in handlers:
            handlers.remove(handler)

    def ingest(self, raw: str | bytes) -> CDPResponse | CDPEvent:
        msg = self.codec.decode_message(raw)
        if isinstance(msg, CDPResponse):
            future = self._pending.pop(msg.id, None)
            if future is not None and not future.done():
                future.set_result(msg)
        else:
            self._history.append(msg)
            if len(self._history) > self._max_history:
                del self._history[: len(self._history) - self._max_history]
            for handler in list(self._listeners.get(msg.method, ())):
                handler(msg)
            for handler in list(self._listeners.get("*", ())):
                handler(msg)
        return msg

    def cancel_all(self, reason: str = "CDP connection closed") -> int:
        cancelled = 0
        for future in self._pending.values():
            if not future.done():
                future.set_exception(CDPError(reason))
                cancelled += 1
        self._pending.clear()
        return cancelled

    @property
    def recent_events(self) -> list[CDPEvent]:
        return list(self._history)

    @property
    def pending_count(self) -> int:
        return len(self._pending)


class CDPWebSocketTransport:
    """Thin optional wrapper around ``websockets`` for sending CDP commands."""

    def __init__(self, ws_url: str, *, bus: CDPMessageBus | None = None) -> None:
        self.ws_url = ws_url
        self.bus = bus or CDPMessageBus()
        self._socket: Any = None
        self._reader_task: asyncio.Task[None] | None = None

    @staticmethod
    def is_available() -> bool:
        return websockets is not None

    async def connect(self) -> None:
        if websockets is None:
            raise CDPError(
                "Optional dependency 'websockets' is not installed. Install with: pip install websockets"
            )
        self._socket = await websockets.connect(self.ws_url)
        self._reader_task = asyncio.create_task(self._read_loop())

    async def _read_loop(self) -> None:
        assert self._socket is not None
        try:
            async for frame in self._socket:
                self.bus.ingest(frame)
        finally:
            self.bus.cancel_all()

    async def send(
        self,
        method: str,
        params: dict[str, Any] | None = None,
        *,
        session_id: str | None = None,
        timeout_seconds: float = 30.0,
    ) -> dict[str, Any]:
        if self._socket is None:
            raise CDPError("CDP WebSocket transport is not connected.")
        cmd, encoded = self.bus.build_command(method, params, session_id=session_id)
        future = self.bus.register_pending(cmd.id)
        await self._socket.send(encoded)
        response = await asyncio.wait_for(future, timeout=timeout_seconds)
        return response.raise_for_error()

    async def close(self) -> None:
        if self._reader_task is not None:
            self._reader_task.cancel()
            try:
                await self._reader_task
            except asyncio.CancelledError:
                pass
            self._reader_task = None
        if self._socket is not None:
            await self._socket.close()
            self._socket = None
        self.bus.cancel_all()
