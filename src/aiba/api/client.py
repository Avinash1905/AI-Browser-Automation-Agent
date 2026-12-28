"""Python SDK client for the ``aiba`` HTTP API with optional ``httpx`` transport."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

try:  # pragma: no cover - optional dependency
    import httpx

    HTTPX_AVAILABLE = True
except ImportError:  # pragma: no cover - default stdlib path
    httpx = None  # type: ignore[assignment]
    HTTPX_AVAILABLE = False


class AibaClientError(RuntimeError):
    """Raised when an API call via :class:`AibaClient` fails."""

    def __init__(self, message: str, *, status_code: int | None = None, payload: Any = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.payload = payload


class AibaClient:
    """Synchronous SDK client using ``httpx`` when available or ``urllib`` fallback."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:8000",
        *,
        api_key: str | None = None,
        timeout: float = 30.0,
        transport: Any = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout
        self._httpx_client: Any = None
        if HTTPX_AVAILABLE and httpx is not None:
            headers = self._default_headers()
            self._httpx_client = httpx.Client(
                base_url=self.base_url,
                headers=headers,
                timeout=timeout,
                transport=transport,
            )

    def _default_headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json", "Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def close(self) -> None:
        if self._httpx_client is not None:
            self._httpx_client.close()

    def __enter__(self) -> AibaClient:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if self._httpx_client is not None:
            try:
                response = self._httpx_client.request(method, path, json=json_body, params=params)
            except Exception as exc:
                raise AibaClientError(f"Request to {method} {path} failed: {exc}") from exc
            if response.status_code >= 400:
                try:
                    detail = response.json()
                except Exception:
                    detail = response.text
                raise AibaClientError(
                    f"HTTP {response.status_code} for {method} {path}",
                    status_code=response.status_code,
                    payload=detail,
                )
            return dict(response.json())

        url = f"{self.base_url}{path}"
        if params:
            query = "&".join(f"{k}={v}" for k, v in params.items() if v is not None)
            if query:
                url = f"{url}?{query}"
        data = json.dumps(json_body).encode("utf-8") if json_body is not None else None
        req = urllib.request.Request(url, data=data, headers=self._default_headers(), method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read().decode("utf-8")
                return dict(json.loads(raw)) if raw else {}
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            raise AibaClientError(
                f"HTTP {exc.code} for {method} {path}",
                status_code=exc.code,
                payload=body,
            ) from exc
        except urllib.error.URLError as exc:
            raise AibaClientError(f"Connection error for {method} {path}: {exc.reason}") from exc

    def health(self) -> dict[str, Any]:
        return self._request("GET", "/health")

    def create_session(
        self,
        *,
        browser_type: str = "chromium",
        headless: bool = True,
        start_url: str | None = None,
        viewport_width: int = 1280,
        viewport_height: int = 720,
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            "/api/v1/sessions",
            json_body={
                "browser_type": browser_type,
                "headless": headless,
                "start_url": start_url,
                "viewport_width": viewport_width,
                "viewport_height": viewport_height,
            },
        )

    def list_sessions(self) -> dict[str, Any]:
        return self._request("GET", "/api/v1/sessions")

    def navigate(self, session_id: str, url: str) -> dict[str, Any]:
        return self._request("POST", f"/api/v1/sessions/{session_id}/navigate", json_body={"url": url})

    def close_session(self, session_id: str) -> dict[str, Any]:
        return self._request("DELETE", f"/api/v1/sessions/{session_id}")

    def create_task(
        self,
        goal: str,
        *,
        session_id: str | None = None,
        start_url: str | None = None,
        max_steps: int = 50,
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            "/api/v1/tasks",
            json_body={
                "goal": goal,
                "session_id": session_id,
                "start_url": start_url,
                "max_steps": max_steps,
            },
        )

    def list_tasks(self) -> dict[str, Any]:
        return self._request("GET", "/api/v1/tasks")

    def get_task(self, task_id: str) -> dict[str, Any]:
        return self._request("GET", f"/api/v1/tasks/{task_id}")

    def cancel_task(self, task_id: str) -> dict[str, Any]:
        return self._request("POST", f"/api/v1/tasks/{task_id}/cancel")

    def create_workflow(
        self,
        name: str,
        steps: list[dict[str, Any]],
        *,
        description: str = "",
        tags: list[str] | None = None,
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            "/api/v1/workflows",
            json_body={"name": name, "steps": steps, "description": description, "tags": tags or []},
        )

    def list_workflows(self) -> dict[str, Any]:
        return self._request("GET", "/api/v1/workflows")

    def run_workflow(
        self,
        workflow_id: str,
        *,
        variables: dict[str, Any] | None = None,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/api/v1/workflows/{workflow_id}/run",
            json_body={"variables": variables or {}, "dry_run": dry_run},
        )

    def extract(
        self,
        *,
        html: str | None = None,
        url: str | None = None,
        mode: str = "auto",
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            "/api/v1/extractions",
            json_body={"html": html, "url": url, "mode": mode},
        )

    def list_approvals(self, *, status: str | None = None) -> dict[str, Any]:
        return self._request("GET", "/api/v1/approvals", params={"status": status} if status else None)

    def decide_approval(self, approval_id: str, decision: str, *, reviewer: str = "cli", comment: str = "") -> dict[str, Any]:
        return self._request(
            "POST",
            f"/api/v1/approvals/{approval_id}/decision",
            json_body={"decision": decision, "reviewer": reviewer, "comment": comment},
        )
