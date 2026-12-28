"""Command-line interface for the AI Browser Automation Agent (``aiba``)."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from aiba import __version__, get_package_info
from aiba.api.app import FASTAPI_AVAILABLE, create_app
from aiba.api.client import AibaClient, AibaClientError
from aiba.api.routes_workflows import extract_html_structured

try:  # pragma: no cover - optional dependency
    import uvicorn

    UVICORN_AVAILABLE = True
except ImportError:  # pragma: no cover - default stdlib path
    uvicorn = None  # type: ignore[assignment]
    UVICORN_AVAILABLE = False


def _print_json(data: Any) -> None:
    print(json.dumps(data, indent=2, sort_keys=True))


def build_parser() -> argparse.ArgumentParser:
    """Build the top-level ``aiba`` argument parser."""
    parser = argparse.ArgumentParser(prog="aiba", description="AI Browser Automation Agent CLI")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000", help="API base URL")
    parser.add_argument("--api-key", default=None, help="Optional bearer API key")
    parser.add_argument("--version", action="version", version=f"aiba {__version__}")

    subparsers = parser.add_subparsers(dest="command")

    info_cmd = subparsers.add_parser("info", help="Print package version and capability info")
    info_cmd.add_argument("--json", action="store_true", help="Emit JSON output")

    serve_cmd = subparsers.add_parser("serve", help="Run the FastAPI HTTP server")
    serve_cmd.add_argument("--host", default="127.0.0.1")
    serve_cmd.add_argument("--port", type=int, default=8000)
    serve_cmd.add_argument("--reload", action="store_true")

    subparsers.add_parser("health", help="Check API server health")

    extract_cmd = subparsers.add_parser("extract", help="Extract tables, links, and headings from HTML")
    extract_cmd.add_argument("--html-file", type=Path, required=True, help="Local HTML file to parse")
    extract_cmd.add_argument("--mode", choices=("auto", "tables", "links", "headings"), default="auto")

    eval_cmd = subparsers.add_parser("eval", help="Run the synthetic web-task benchmark harness")
    eval_cmd.add_argument("--json", action="store_true", help="Emit full JSON benchmark report")

    sess_cmd = subparsers.add_parser("session", help="Manage remote browser sessions")
    sess_sub = sess_cmd.add_subparsers(dest="session_action")
    sess_create = sess_sub.add_parser("create")
    sess_create.add_argument("--browser", choices=("chromium", "firefox", "webkit"), default="chromium")
    sess_create.add_argument("--url", default=None)
    sess_sub.add_parser("list")
    sess_close = sess_sub.add_parser("close")
    sess_close.add_argument("session_id")

    task_cmd = subparsers.add_parser("task", help="Manage automation tasks")
    task_sub = task_cmd.add_subparsers(dest="task_action")
    task_create = task_sub.add_parser("create")
    task_create.add_argument("goal")
    task_create.add_argument("--url", default=None)
    task_create.add_argument("--session-id", default=None)
    task_sub.add_parser("list")
    task_get = task_sub.add_parser("get")
    task_get.add_argument("task_id")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point for the ``aiba`` console script."""
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.command is None or args.command == "info":
        info = get_package_info()
        if getattr(args, "json", False):
            _print_json(
                {
                    "name": info.name,
                    "version": info.version,
                    "description": info.description,
                    "fastapi_available": FASTAPI_AVAILABLE,
                    "uvicorn_available": UVICORN_AVAILABLE,
                }
            )
        else:
            print(info.format_banner())
        return 0

    if args.command == "serve":
        if not FASTAPI_AVAILABLE or not UVICORN_AVAILABLE or uvicorn is None:
            print(
                "Error: 'aiba serve' requires optional dependencies 'fastapi' and 'uvicorn'.",
                file=sys.stderr,
            )
            return 2
        app = create_app()
        uvicorn.run(app, host=args.host, port=args.port, reload=args.reload)
        return 0

    if args.command == "extract":
        html = args.html_file.read_text(encoding="utf-8")
        _print_json(extract_html_structured(html, mode=args.mode))
        return 0

    if args.command == "eval":
        from aiba.eval.benchmark import run_default_benchmark

        report = run_default_benchmark()
        if args.json:
            _print_json(report.to_dict())
        else:
            print(report.format_summary())
        return 0

    try:
        with AibaClient(base_url=args.base_url, api_key=args.api_key) as client:
            if args.command == "health":
                _print_json(client.health())
                return 0
            if args.command == "session":
                if args.session_action == "create":
                    _print_json(client.create_session(browser_type=args.browser, start_url=args.url))
                    return 0
                if args.session_action == "list":
                    _print_json(client.list_sessions())
                    return 0
                if args.session_action == "close":
                    _print_json(client.close_session(args.session_id))
                    return 0
                parser.error("Specify a session action: create, list, or close.")
            if args.command == "task":
                if args.task_action == "create":
                    _print_json(client.create_task(args.goal, session_id=args.session_id, start_url=args.url))
                    return 0
                if args.task_action == "list":
                    _print_json(client.list_tasks())
                    return 0
                if args.task_action == "get":
                    _print_json(client.get_task(args.task_id))
                    return 0
                parser.error("Specify a task action: create, list, or get.")
    except AibaClientError as exc:
        print(f"API error: {exc}", file=sys.stderr)
        return 1

    parser.print_help()
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
