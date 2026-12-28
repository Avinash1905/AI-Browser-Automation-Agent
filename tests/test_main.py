"""Smoke tests for top-level package metadata and the ``aiba`` CLI."""

from __future__ import annotations

import json
from pathlib import Path

from aiba import PACKAGE_NAME, __version__, get_package_info
from aiba.cli import main


def test_package_metadata() -> None:
    info = get_package_info()
    assert info.name == PACKAGE_NAME == "aiba"
    assert info.version == __version__
    assert "aiba v" in info.format_banner()


def test_cli_info_json(capsys: object) -> None:
    exit_code = main(["info", "--json"])
    assert exit_code == 0
    captured = capsys.readouterr()  # type: ignore[attr-defined]
    payload = json.loads(captured.out)
    assert payload["name"] == "aiba"
    assert payload["version"] == __version__


def test_cli_extract_html_file(tmp_path: Path, sample_html: str, capsys: object) -> None:
    html_file = tmp_path / "sample.html"
    html_file.write_text(sample_html, encoding="utf-8")
    exit_code = main(["extract", "--html-file", str(html_file), "--mode", "auto"])
    assert exit_code == 0
    captured = capsys.readouterr()  # type: ignore[attr-defined]
    data = json.loads(captured.out)
    assert len(data["tables"]) == 1
    assert data["tables"][0]["rows"][0] == ["Keyboard", "$79"]
    assert any(link["href"] == "/cart" for link in data["links"])


def test_cli_eval_json(capsys: object) -> None:
    exit_code = main(["eval", "--json"])
    assert exit_code == 0
    captured = capsys.readouterr()  # type: ignore[attr-defined]
    report = json.loads(captured.out)
    assert report["summary"]["total_tasks"] >= 5
    assert report["summary"]["success_rate"] == 1.0
