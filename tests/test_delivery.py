"""Tests for the container-friendly full pipeline runner."""

from pathlib import Path
from typing import Any

from scripts import run_all


def test_run_all_executes_pipeline_in_dependency_order(monkeypatch: Any) -> None:
    """Run each build step in order and stop on subprocess failure."""
    calls: list[list[str]] = []

    def fake_run(command: list[str], cwd: Path, check: bool) -> None:
        assert cwd.is_dir()
        assert check is True
        calls.append(command)

    monkeypatch.setattr(run_all.subprocess, "run", fake_run)
    assert run_all.main() == 0
    assert [command[-1] for command in calls] == [
        "scripts/run_tests.py",
        "scripts/generate_data.py",
        "detect",
        "evaluate",
        "stream",
        "report",
    ]
