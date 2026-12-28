"""HMAC-SHA256 webhook signing, verification, and workflow alert dispatch."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import hashlib
import hmac
import json
import time
from typing import Any, Callable
import urllib.error
import urllib.request

SIGNATURE_HEADER = "X-Aiba-Signature"
TIMESTAMP_HEADER = "X-Aiba-Timestamp"
SIGNATURE_PREFIX = "sha256="


class AlertSeverity(str, Enum):
    """Severity levels for workflow notification events."""

    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


@dataclass(frozen=True, slots=True)
class AlertEvent:
    """Structured workflow alert payload delivered to webhook subscribers."""

    event_type: str
    severity: AlertSeverity
    message: str
    workflow_name: str = ""
    details: dict[str, Any] = field(default_factory=dict)
    timestamp: float = field(default_factory=time.time)

    def to_json_bytes(self) -> bytes:
        """Encode the event deterministically as UTF-8 JSON bytes."""
        payload = {
            "event_type": self.event_type,
            "severity": self.severity.value,
            "message": self.message,
            "workflow_name": self.workflow_name,
            "details": self.details,
            "timestamp": self.timestamp,
        }
        return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")


@dataclass(frozen=True, slots=True)
class WebhookEndpoint:
    """Subscribed webhook destination with secret and severity filter."""

    name: str
    url: str
    secret: str
    min_severity: AlertSeverity = AlertSeverity.INFO
    event_types: frozenset[str] | None = None
    timeout_s: float = 5.0

    def accepts(self, event: AlertEvent) -> bool:
        """Check whether ``event`` matches this endpoint's routing filters."""
        order = {
            AlertSeverity.INFO: 0,
            AlertSeverity.WARNING: 1,
            AlertSeverity.CRITICAL: 2,
        }
        if order[event.severity] < order[self.min_severity]:
            return False
        if self.event_types is not None and event.event_type not in self.event_types:
            return False
        return True


@dataclass(frozen=True, slots=True)
class DeliveryResult:
    """Outcome of delivering a signed alert to one webhook endpoint."""

    endpoint_name: str
    delivered: bool
    status_code: int | None
    attempts: int
    error: str | None = None


def sign_payload(secret: str, payload: bytes, timestamp: int) -> str:
    """Compute an HMAC-SHA256 signature over ``f"{timestamp}." + payload``."""
    if not secret:
        raise ValueError("Webhook secret must not be empty")
    signed_content = f"{timestamp}.".encode("ascii") + payload
    digest = hmac.new(secret.encode("utf-8"), signed_content, hashlib.sha256).hexdigest()
    return f"{SIGNATURE_PREFIX}{digest}"


def verify_signature(
    secret: str,
    payload: bytes,
    timestamp: int,
    signature_header: str,
    *,
    now: int | None = None,
    tolerance_s: int = 300,
) -> bool:
    """Verify HMAC signature in constant time and reject stale timestamps."""
    if not secret or not signature_header.startswith(SIGNATURE_PREFIX):
        return False
    current_ts = int(time.time()) if now is None else int(now)
    if tolerance_s >= 0 and abs(current_ts - timestamp) > tolerance_s:
        return False
    expected = sign_payload(secret, payload, timestamp)
    return hmac.compare_digest(expected, signature_header)


def build_signed_headers(
    secret: str,
    payload: bytes,
    *,
    timestamp: int | None = None,
) -> dict[str, str]:
    """Construct HTTP headers carrying the HMAC signature and timestamp."""
    ts = int(time.time()) if timestamp is None else int(timestamp)
    return {
        "Content-Type": "application/json",
        TIMESTAMP_HEADER: str(ts),
        SIGNATURE_HEADER: sign_payload(secret, payload, ts),
    }


TransportFn = Callable[[str, bytes, dict[str, str], float], int]


def urllib_transport(url: str, body: bytes, headers: dict[str, str], timeout_s: float) -> int:
    """Default stdlib HTTP POST transport returning the response status code."""
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            return int(resp.status)
    except urllib.error.HTTPError as exc:
        return int(exc.code)


class AlertDispatcher:
    """Routes :class:`AlertEvent` instances to matching signed webhook endpoints."""

    def __init__(
        self,
        endpoints: list[WebhookEndpoint] | None = None,
        *,
        transport: TransportFn = urllib_transport,
        max_retries: int = 2,
    ) -> None:
        self.endpoints: list[WebhookEndpoint] = list(endpoints) if endpoints else []
        self.transport = transport
        self.max_retries = max(0, max_retries)

    def add_endpoint(self, endpoint: WebhookEndpoint) -> None:
        """Register a new webhook endpoint."""
        self.endpoints.append(endpoint)

    def dispatch(
        self,
        event: AlertEvent,
        *,
        timestamp: int | None = None,
    ) -> list[DeliveryResult]:
        """Deliver ``event`` to every matching endpoint with retry tracking."""
        body = event.to_json_bytes()
        ts = int(time.time()) if timestamp is None else int(timestamp)
        results: list[DeliveryResult] = []

        for endpoint in self.endpoints:
            if not endpoint.accepts(event):
                continue
            headers = build_signed_headers(endpoint.secret, body, timestamp=ts)
            attempts = 0
            status_code: int | None = None
            last_error: str | None = None
            delivered = False

            while attempts <= self.max_retries:
                attempts += 1
                try:
                    status_code = self.transport(endpoint.url, body, headers, endpoint.timeout_s)
                    if 200 <= status_code < 300:
                        delivered = True
                        last_error = None
                        break
                    last_error = f"HTTP {status_code}"
                except Exception as exc:  # noqa: BLE001
                    last_error = f"{type(exc).__name__}: {exc}"

            results.append(
                DeliveryResult(
                    endpoint_name=endpoint.name,
                    delivered=delivered,
                    status_code=status_code,
                    attempts=attempts,
                    error=last_error,
                )
            )
        return results
