"""Tests for the D5 result contract and artifact readers."""

from pathlib import Path

import pandas as pd
import pytest

from factory_agent.config import load_config
from factory_agent.results import (
    _figure_data,
    _hint_accuracy,
    _numeric_total,
    _read_ai_log,
    _read_json,
    _read_jsonl,
    _resolve,
    _review_counts,
    _stream_equivalence,
    _test_duration,
    build_results,
)


def test_result_readers_and_numeric_duration(tmp_path: Path) -> None:
    """Read JSON artifacts and preserve missing time totals as unknown."""
    json_path = tmp_path / "record.json"
    json_path.write_text('{"ok": true}', encoding="utf-8")
    assert _read_json(json_path) == {"ok": True}
    jsonl_path = tmp_path / "records.jsonl"
    jsonl_path.write_text('{"event": "open"}\n', encoding="utf-8")
    assert _read_jsonl(jsonl_path) == [{"event": "open"}]
    assert _resolve(tmp_path, "record.json") == json_path
    assert _numeric_total(["1.5", "2"]) == 3.5
    assert _numeric_total(["", "2"]) is None
    with pytest.raises(ValueError, match="non-numeric"):
        _numeric_total(["unknown"])
    assert _test_duration(tmp_path / "absent.xml", {}) is None
    assert _test_duration(tmp_path / "absent.xml", {"duration_s": "3.2"}) == 3.2


def test_ai_log_review_counts_and_junit_duration(tmp_path: Path) -> None:
    """Validate the usage log header and extract review and JUnit summaries."""
    log_path = tmp_path / "ai.csv"
    log_path.write_text(
        "date,tool,free_plan_verified,stage,task,prompt_summary,outcome,manual_changes,"
        "minutes_with_ai,minutes_estimated_without_ai,evidence_path\n"
        "2026-01-01,Codex,yes,D5,report,summary,done,none,,,evidence.md\n",
        encoding="utf-8",
    )
    assert _read_ai_log(log_path)[0]["tool"] == "Codex"
    docs = tmp_path / "docs" / "code_review"
    docs.mkdir(parents=True)
    (docs / "round1_codex.md").write_text(
        "| High | finding | Fixed |\n| Low | other | Open |\n", encoding="utf-8"
    )
    (docs / "round2_codex.md").write_text("## Remaining items\n- one\n- two\n", encoding="utf-8")
    (docs / "cross_review_claude.md").write_text("reviewed", encoding="utf-8")
    assert _review_counts(tmp_path) == {
        "round1_issues": 2,
        "round1_fixed": 1,
        "round2_remaining": 2,
    }
    junit = tmp_path / "junit.xml"
    junit.write_text('<testsuites time="1.75"/>', encoding="utf-8")
    assert _test_duration(junit, {}) == 1.75


def test_hint_accuracy_and_stream_equivalence() -> None:
    """Compare incident hints with labels and match closed stream incidents."""
    source = pd.DataFrame(
        {
            "timestamp": pd.to_datetime(["2026-01-01", "2026-01-02"]),
            "label": ["abnormal", "normal"],
            "fault_type": ["overheat", "normal"],
        }
    )
    incidents = [
        {
            "start": "2026-01-01",
            "end": "2026-01-01",
            "fault_hint": "overheat",
        }
    ]
    assert _hint_accuracy(incidents, source)["overall"] == 1.0
    closed = [{"event": "incident_closed", "incident": {"incident_id": "INC-1"}}]
    assert _stream_equivalence([{"incident_id": "INC-1"}], closed)
    assert not _stream_equivalence([], closed)


def test_figure_data_and_missing_pipeline_artifact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Prepare chart series from a sensor CSV and fail clearly without inputs."""
    config = load_config("config.yaml")
    source = tmp_path / "sensor.csv"
    pd.DataFrame(
        {
            "timestamp": ["t0", "t1"],
            "temp": [20.0, config.data.error_code],
            "pressure": [2.0, 2.1],
            "vibration": [0.1, 0.2],
            "label": ["normal", "abnormal"],
        }
    ).to_csv(source, index=False)
    configured = config.model_copy(
        update={"data": config.data.model_copy(update={"csv_path": str(source)})}
    )
    detections = pd.DataFrame(
        {
            "timestamp": ["t0", "t1"],
            "rule_score": [0.0, 0.5],
            "if_score": [0.1, 0.7],
            "fused_score": [0.1, 0.7],
            "is_alert": [False, True],
        }
    )
    data = _figure_data(tmp_path, configured, detections)
    assert data["timeseries"]["abnormal"] == [False, True]
    monkeypatch.setattr("factory_agent.results.load_config", lambda _: config)
    with pytest.raises(FileNotFoundError, match="pipeline artifact"):
        build_results(tmp_path / "missing.yaml")
