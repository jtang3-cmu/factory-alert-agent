"""Tests for the results, report, and presentation contract."""

import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
from jinja2 import UndefinedError

from factory_agent.report import (
    _environment,
    _result_value,
    build_slides_input,
    generate_demo_gif,
    render_figures,
    render_report,
    validate_slides_input,
)
from factory_agent.results import RESULT_KEYS, validate_results


@pytest.fixture
def valid_results(tmp_path: Path) -> dict[str, Any]:
    """Provide the minimum complete results contract and placeholder figures."""
    figures = {
        name: str(tmp_path / f"{name}.png")
        for name in (
            "timeseries",
            "scores",
            "metrics",
            "confusion",
            "per_fault",
            "architecture",
        )
    }
    for figure in figures.values():
        Path(figure).touch()
    methods = {
        name: {"precision": 0.5, "recall": 0.6, "f1": 0.55, "fpr": 0.1}
        for name in ("threshold", "iforest", "fused")
    }
    return {
        "meta": {
            "generated_at": "now",
            "seed": 42,
            "config_hash": "x",
            "git_commit": None,
            "version": "0.1",
        },
        "data": {
            "n_rows": 10,
            "n_abnormal": 3,
            "abnormal_ratio": 0.3,
            "fault_counts": {},
            "group_counts": {"threshold_visible": 2, "threshold_blind": 1},
            "fault_group_types": {
                "threshold_visible": ["overheat"],
                "threshold_blind": ["sensor_stuck"],
            },
            "missing_cells": 0,
            "error_codes": 0,
            "unfilled": 0,
            "unscorable": 0,
        },
        "metrics": {
            "row_level": {
                **methods,
                "fused": {**methods["fused"], "confusion": [[4, 1], [1, 4]]},
            },
            "event_level": {
                "events_total": 1,
                "events_detected": 1,
                "detection_rate": 1.0,
                "mean_delay_rows": 1,
                "max_delay_rows": 1,
                "false_alert_incidents_per_100_normal": 0.0,
            },
            "per_fault": {
                "overheat": {"recall": 1.0, "mean_delay_rows": 1, "lead_time_median_rows": 0}
            },
            "per_group": {
                "threshold_visible": {
                    "threshold": {"recall": 1.0},
                    "iforest": {"recall": 0.5},
                    "fused": {"recall": 1.0},
                },
                "threshold_blind": {
                    "threshold": {"recall": 0.0},
                    "iforest": {"recall": 1.0},
                    "fused": {"recall": 1.0},
                },
            },
            "hint_accuracy": {},
            "robustness": {"seeds": [10, 11], "f1_mean": 0.5, "f1_std": 0.1},
            "targets": {
                "fused_f1": 0.75,
                "event_detection_rate": 0.9,
                "false_incidents_per_100_normal_rows": 2,
                "robustness_f1_std": 0.08,
            },
            "ablation": [
                {"name": "baseline", "row": {"f1": 0.5}, "event": {"detection_rate": 0.8}}
            ],
        },
        "incidents": [],
        "agent": {
            "n_incidents": 0,
            "n_tickets": 0,
            "advisor_source_counts": {"template": 0, "ollama": 0},
            "prompt_versions": {"status": "ok"},
        },
        "stream": {
            "equivalent_to_batch": True,
            "per_row_ms_p50": 1.0,
            "per_row_ms_p95": 2.0,
            "warmup_rows": 3,
        },
        "tests": {
            "total": 10,
            "passed": 10,
            "failed": 0,
            "skipped": 0,
            "coverage_percent": 90.0,
            "duration_s": 1.0,
        },
        "ai_usage": {
            "entries": 1,
            "tools": ["Codex"],
            "total_minutes_with_ai": None,
            "total_minutes_estimated_without_ai": None,
            "estimated_saving_ratio": None,
            "free_plan_evidence": [],
        },
        "figures": figures,
        "model": {"n_estimators": 100, "alert_threshold": 0.5, "fusion": "max"},
        "presentation": {
            "language": "zh-TW",
            "duration_min": 15.5,
            "slide_minutes": [0.5, 1, 1.5, 1.5, 1.5, 1.5, 3, 1, 0.5, 2, 1, 0.5],
        },
        "report_constraints": {"max_pages": 3, "figure_width_percent": 45},
        "figure_data": {
            "timeseries": {
                "timestamps": ["t0", "t1", "t2"],
                "sensors": {
                    "temp": [20.0, 21.0, 22.0],
                    "pressure": [2.0, 2.1, 2.2],
                    "vibration": [0.1, 0.2, 0.3],
                },
                "abnormal": [False, True, False],
            },
            "scores": {
                "rule_score": [0.1, 0.5, 0.2],
                "if_score": [0.2, 0.6, 0.3],
                "fused_score": [0.2, 0.6, 0.3],
            },
        },
    }


def test_t_rpt_01_report_template_has_no_numeric_literals() -> None:
    """Ensure report numbers are emitted only through results template expressions."""
    template = Path("templates/report.md.j2").read_text(encoding="utf-8")
    outside_expressions = re.sub(r"{{.*?}}|{%.*?%}", "", template, flags=re.DOTALL)
    assert re.search(r"(?<![A-Za-z0-9])\d+(?:\.\d+)?", outside_expressions) is None


def test_t_rpt_02_slides_input_has_valid_sources_and_figures(
    valid_results: dict[str, Any], tmp_path: Path
) -> None:
    """Build all slides and verify their source keys and figure paths."""
    slides = build_slides_input(valid_results, tmp_path)
    validate_slides_input(slides, valid_results, tmp_path)
    assert slides["deck"]["slide_count"] == 12
    assert slides["deck"]["duration_min"] == sum(valid_results["presentation"]["slide_minutes"])


def test_t_rpt_03_missing_results_sections_raise() -> None:
    """Reject results that do not satisfy the documented schema."""
    with pytest.raises(ValueError, match="missing required sections"):
        validate_results({})
    assert RESULT_KEYS


def test_t_rpt_04_slide_with_missing_figure_is_rejected(
    valid_results: dict[str, Any], tmp_path: Path
) -> None:
    """Reject a slide when its referenced figure is absent."""
    slides = build_slides_input(valid_results, tmp_path)
    Path(slides["slides"][0]["figure"]).unlink()
    with pytest.raises(ValueError, match="figure is missing"):
        validate_slides_input(slides, valid_results, tmp_path)


def test_report_helpers_resolve_values_and_load_templates(tmp_path: Path) -> None:
    """Resolve nested source keys and load project Jinja templates strictly."""
    assert _result_value({"metrics": {"f1": [0.5]}}, "metrics.f1[0]") == 0.5
    with pytest.raises(ValueError, match="invalid result source key"):
        _result_value({"metrics": {"bad": []}}, "metrics.bad[-1]")
    template_dir = tmp_path / "templates"
    template_dir.mkdir()
    (template_dir / "example.j2").write_text("{{ value }}", encoding="utf-8")
    environment = _environment(tmp_path)
    with pytest.raises(UndefinedError):
        environment.get_template("example.j2").render()
    assert environment.get_template("example.j2").render(value="ok") == "ok"


def test_report_figures_and_demo_gif_use_results_data(
    valid_results: dict[str, Any], tmp_path: Path
) -> None:
    """Render the six report figures and animated demo from results values."""
    results_path = tmp_path / "results.json"
    results_path.write_text(__import__("json").dumps(valid_results), encoding="utf-8")
    figures = render_figures(results_path)
    assert len(figures) == 6
    assert all(path.is_file() and path.stat().st_size > 0 for path in figures)
    gif = generate_demo_gif(results_path, tmp_path / "demo.gif")
    assert gif.is_file() and gif.stat().st_size > 0


def test_render_report_creates_portable_outputs_without_pdf_engine(
    valid_results: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Render HTML, slides, and GIF when PDF rendering has no installed engine."""
    config_path = tmp_path / "config.yaml"
    shutil.copy("config.yaml", config_path)
    shutil.copy("pyproject.toml", tmp_path / "pyproject.toml")
    shutil.copytree("templates", tmp_path / "templates")
    output_dir = tmp_path / "outputs"
    output_dir.mkdir()
    payload = valid_results
    figure_dir = output_dir / "figures"
    figure_dir.mkdir()
    payload["figures"] = {
        name: str(figure_dir / Path(path).name) for name, path in valid_results["figures"].items()
    }
    for path in payload["figures"].values():
        Path(path).touch()

    def fake_build_results(_: str | Path) -> dict[str, Any]:
        (output_dir / "results.json").write_text(
            __import__("json").dumps(payload), encoding="utf-8"
        )
        return payload

    def fake_subprocess_run(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        command = args[0]
        if "--output" in command:
            raise subprocess.CalledProcessError(1, command, stderr="PDF engine missing")
        return subprocess.CompletedProcess(command, 0, stdout="<p>report</p>", stderr="")

    monkeypatch.setattr("factory_agent.report.build_results", fake_build_results)
    monkeypatch.setattr("factory_agent.report.render_figures", lambda _: [])
    monkeypatch.setattr("factory_agent.report.shutil.which", lambda _: "pandoc")
    monkeypatch.setattr("factory_agent.report.subprocess.run", fake_subprocess_run)
    artifacts = render_report(config_path)
    assert artifacts["html"].is_file()
    assert artifacts["slides"].is_file()
    assert artifacts["outline"].is_file()
    assert artifacts["gif"].is_file()
    assert artifacts["pdf"] is None
