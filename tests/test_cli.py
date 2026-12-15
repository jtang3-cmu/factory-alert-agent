"""Integration tests for the D2 detect and evaluate commands."""

import json
from pathlib import Path

import pytest
import yaml

from factory_agent.cli import main


def _temporary_config(tmp_path: Path) -> Path:
    """Create a config that reuses checked-in data and writes into a temp folder."""
    raw = yaml.safe_load(Path("config.yaml").read_text(encoding="utf-8"))
    raw["agent"]["use_ollama"] = False
    raw["data"]["csv_path"] = str(Path("data/sensor_data.csv").resolve())
    raw["paths"]["outputs"] = str(tmp_path / "outputs")
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
    return path


def test_cli_detect_writes_scores_incidents_and_model(tmp_path: Path) -> None:
    """The detect command writes every requested row score and model artifact."""
    config_path = _temporary_config(tmp_path)
    assert main(["detect", "--config", str(config_path)]) == 0
    output_dir = tmp_path / "outputs"
    detections = output_dir / "detections.csv"
    assert detections.exists()
    import pandas as pd

    frame = pd.read_csv(detections)
    assert {
        "rule_score",
        "if_score",
        "fused",
        "fused_score",
        "is_alert",
        "alert_type",
        "incident_id",
    } <= set(frame.columns)
    assert (output_dir / "incidents.json").exists()
    assert (output_dir / "iforest_model.joblib").exists()
    assert (output_dir / "alerts.jsonl").exists()
    assert (output_dir / "agent_trace.jsonl").exists()
    assert (output_dir / "tickets.json").exists()


def test_cli_evaluate_tunes_on_development_seeds_and_writes_metrics(tmp_path: Path) -> None:
    """The evaluate command tunes only on dev seeds and persists reproducible output."""
    config_path = _temporary_config(tmp_path)
    assert main(["evaluate", "--config", str(config_path)]) == 0
    output_path = tmp_path / "outputs" / "evaluation.json"
    assert output_path.exists()
    result = json.loads(output_path.read_text(encoding="utf-8"))
    assert result["development_tuning"]["development_seeds"] == list(range(100, 110))
    assert 0.0 <= result["alert_threshold"] <= 1.0
    assert set(("threshold_only", "if_only", "fused")) <= set(result)
    assert result["robustness"]["seeds"] == list(range(20))
    assert set(result["ablation"]) == {
        "threshold_only",
        "if_only",
        "fused_max",
        "fused_weighted",
        "without_rolling_features",
        "without_hard_breach_floor",
    }
    assert result["prompt_versions"]["status"] == "skipped"
    saved_config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    assert saved_config["detector"]["alert_threshold"] == pytest.approx(result["alert_threshold"])


def test_cli_stream_replays_post_baseline_rows(tmp_path: Path) -> None:
    """The stream command emits causal events and per-row latency metadata."""
    config_path = _temporary_config(tmp_path)
    assert main(["stream", "--config", str(config_path)]) == 0
    output_dir = tmp_path / "outputs"
    events_path = output_dir / "stream_events.jsonl"
    latency_path = output_dir / "stream_latency.json"
    assert events_path.exists()
    assert latency_path.exists()
    latency = json.loads(latency_path.read_text(encoding="utf-8"))
    run_config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    assert latency["rows"] == run_config["data"]["n_rows"] - run_config["data"]["baseline_rows"]
    assert latency["p50_ms"] >= 0
    assert latency["p95_ms"] >= latency["p50_ms"]


def _alert_fixture(alert_type: str) -> tuple[dict[str, object], dict[str, object]]:
    """Build a minimal incident and advice pair for terminal formatting."""
    incident: dict[str, object] = {
        "incident_id": "INC-0003",
        "alert_type": alert_type,
        "start": "2024-06-03 23:42:00",
        "end": "2024-06-03 23:49:00",
        "n_rows": 8,
        "peak_score": 0.91,
        "dominant_sensor": "vibration",
        "fault_hint": "bearing_wear",
        "eta_minutes": 6.0 if alert_type == "PATTERN" else None,
        "has_hard_breach": alert_type == "BREACH",
    }
    advice: dict[str, object] = {
        "probable_cause": "Bearing lubrication may be insufficient.",
        "actions": ["Lubricate", "Check bolts"],
        "urgency": "Within the current shift",
        "sop_refs": ["SOP-VIB-01"],
        "source": "template",
    }
    return incident, advice


def test_format_alert_breach_matches_spec_layout() -> None:
    """BREACH alerts render the spec-agent §8.5 box with span, score, SOP and ticket."""
    from factory_agent.cli import _display_width, format_alert
    from factory_agent.config import load_config

    cfg = load_config("config.yaml")
    incident, advice = _alert_fixture("BREACH")
    lines = format_alert(incident, advice, "TCK-0002", cfg).splitlines()
    assert lines[0].startswith("┌─ INC-0003 ─ BREACH ─ 2024-06-03 23:42 → 23:49 (8 min)")
    assert lines[-1].startswith("└") and lines[-1].endswith("┘")
    assert len({_display_width(line) for line in lines}) == 1
    body = "\n".join(lines)
    assert "Score 0.91" in body and "主要感測器: vibration" in body
    assert "類型推測: bearing_wear" in body and "預測: 已突破題目門檻" in body
    assert "建議: 1) Lubricate  2) Check bolts" in body
    assert "SOP: SOP-VIB-01 | 緊急程度: Within the current shift | 工單: TCK-0002" in body
    assert "來源: template" in body
    assert "未突破門檻" not in body


def test_format_alert_pattern_adds_note_and_eta() -> None:
    """PATTERN alerts add the no-breach note and a configured-threshold ETA line."""
    from factory_agent.cli import format_alert
    from factory_agent.config import load_config

    cfg = load_config("config.yaml")
    incident, advice = _alert_fixture("PATTERN")
    body = format_alert(incident, advice, None, cfg)
    threshold = cfg.abnormal_threshold["vibration_high"]
    assert "─ PATTERN ─" in body
    assert f"預測: 約 6.0 分鐘後震動突破 {threshold:g}" in body
    assert "說明: 未突破門檻，ML 偵測到異常模式" in body
    assert "工單: none" in body


def test_drain_advice_emits_only_finished_futures_until_wait() -> None:
    """T-AGT-07: finished LLM advice is emitted immediately; unfinished stays pending."""
    from concurrent.futures import Future

    from factory_agent.advisor import Advice
    from factory_agent.cli import _drain_advice

    advice = Advice(
        alert_type="PATTERN",
        probable_cause="cause",
        actions=["act"],
        urgency="Review",
        sop_refs=[],
        confidence=0.5,
        source="ollama",
    )
    done: Future[tuple[Advice, bool]] = Future()
    done.set_result((advice, False))
    slow: Future[tuple[Advice, bool]] = Future()
    pending = [("INC-0001", done), ("INC-0002", slow)]
    events: list[dict[str, object]] = []
    _drain_advice(pending, events, wait=False)
    assert [event["incident_id"] for event in events] == ["INC-0001"]
    assert events[0]["event"] == "advice_updated"
    assert [item[0] for item in pending] == ["INC-0002"]
    slow.set_result((advice, True))
    _drain_advice(pending, events, wait=True)
    assert [event["incident_id"] for event in events] == ["INC-0001", "INC-0002"]
    assert events[1]["fallback"] is True
    assert pending == []


def test_cli_stream_opens_with_template_then_updates_advice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """T-AGT-07: stream opens incidents with template advice and adds advice_updated."""
    from factory_agent import cli
    from factory_agent.advisor import OllamaAdvisor, TemplateAdvisor

    class InstantAdvisor(OllamaAdvisor):
        def advise(self, incident, sops, context):  # type: ignore[no-untyped-def]
            advice = self.template.advise(incident, sops).model_copy(update={"source": "ollama"})
            return advice, False

    monkeypatch.setattr(cli, "build_advisor", lambda cfg: InstantAdvisor(cfg, TemplateAdvisor(cfg)))
    config_path = _temporary_config(tmp_path)
    assert main(["stream", "--config", str(config_path)]) == 0
    lines = (tmp_path / "outputs" / "stream_events.jsonl").read_text(encoding="utf-8")
    events = [json.loads(line) for line in lines.splitlines()]
    opened = [event for event in events if event["event"] == "incident_opened"]
    updates = [event for event in events if event["event"] == "advice_updated"]
    assert opened
    assert all(event["advice"]["source"] == "template" for event in opened)
    assert sorted(event["incident_id"] for event in updates) == sorted(
        event["incident"]["incident_id"] for event in opened
    )
    assert all(event["advice"]["source"] == "ollama" for event in updates)
    for update in updates:
        opened_at = next(
            index
            for index, event in enumerate(events)
            if event["event"] == "incident_opened"
            and event["incident"]["incident_id"] == update["incident_id"]
        )
        assert events.index(update) > opened_at


def test_stream_status_reports_latency_alert_and_open_incident() -> None:
    """The live stream table shows per-row latency, running p95 and incident state."""
    import pandas as pd
    from rich.console import Console

    from factory_agent.cli import _stream_status, build_stream_table

    row = pd.Series({"timestamp": "2024-06-03 21:10:00"})
    scored: dict[str, object] = {"fused_score": 0.9, "is_alert": True, "alert_type": "PATTERN"}
    status = _stream_status(3, 380, row, scored, [1.0, 2.0, 4.0], "INC-0001", 1)
    assert status["進度"] == "3/380"
    assert status["分數"] == "0.900"
    assert status["警報"] == "PATTERN"
    assert status["本筆延遲 (ms)"] == "4.00"
    assert status["進行中事件"] == "INC-0001"
    unscored = _stream_status(1, 380, row, {"fused_score": None, "is_alert": False}, [1.0], None, 0)
    assert unscored["分數"] == "未評分" and unscored["警報"] == "—"
    console = Console(record=True, width=80)
    console.print(build_stream_table(status))
    rendered = console.export_text()
    assert "本筆延遲 (ms)" in rendered and "INC-0001" in rendered
