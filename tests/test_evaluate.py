"""Tests for row, event, group, and development threshold evaluation."""

import json
from typing import Any

import pandas as pd

from factory_agent.config import load_config
from factory_agent.detector import threshold_check
from factory_agent.evaluate import (
    _fault_metrics,
    _row_metrics,
    evaluate_ablations,
    evaluate_methods,
    evaluate_prompt_versions,
    evaluate_robustness,
)
from factory_agent.incidents import build_incidents


def _evaluation_case() -> tuple[pd.DataFrame, pd.DataFrame, pd.Series, pd.DataFrame]:
    """Build one event, one tolerance hit, and one false incident."""
    rows = 20
    data = pd.DataFrame(
        {
            "timestamp": pd.date_range("2024-01-01", periods=rows, freq="min"),
            "label": ["abnormal" if index in (5, 6) else "normal" for index in range(rows)],
            "fault_type": ["overheat" if index in (5, 6) else "normal" for index in range(rows)],
            "unscorable": [False] * rows,
            "temp": [47.0] * rows,
            "pressure": [1.02] * rows,
            "vibration": [0.03] * rows,
            "temp_clean": [47.0] * rows,
            "pressure_clean": [1.02] * rows,
            "vibration_clean": [0.03] * rows,
        }
    )
    for sensor in ("temp", "pressure", "vibration"):
        data[f"z_{sensor}"] = 0.1
        data[f"rstd_{sensor}"] = 0.1
        data[f"delta_{sensor}"] = 0.1
        data[f"rstd_raw_{sensor}"] = 0.1
    data.loc[5:6, "temp"] = [53.0, 54.0]
    data.loc[5:6, "temp_clean"] = [53.0, 54.0]
    config = load_config("config.yaml")
    threshold = threshold_check(data, config)
    if_scores = pd.Series([0.9 if index in (4, 13) else 0.1 for index in range(rows)])
    fused = pd.DataFrame(
        {
            "if_score": if_scores,
            "fused_score": [1.0 if index == 5 else if_scores.iloc[index] for index in range(rows)],
            "is_alert": [index in (4, 5, 13) for index in range(rows)],
            "alert_type": [
                "BREACH" if index == 5 else "PATTERN" if index in (4, 13) else None
                for index in range(rows)
            ],
            "escalated": [False] * rows,
            "scored": [True] * rows,
        }
    )
    return data, threshold, if_scores, fused


def test_evl_01_row_metrics_match_hand_calculation() -> None:
    """T-EVL-01: binary row metrics match a four-row hand calculation."""
    result = _row_metrics(
        pd.Series([True, False, True, False]),
        pd.Series([True, True, False, False]),
    )
    assert result["precision"] == 0.5
    assert result["recall"] == 0.5
    assert result["f1"] == 0.5
    assert result["fpr"] == 0.5
    assert result["confusion_matrix"] == [[1, 1], [1, 1]]


def test_evl_02_event_tolerance_delay_and_false_incidents() -> None:
    """T-EVL-02: tolerance detects early alerts and counts a separate false incident."""
    config = load_config("config.yaml")
    data, threshold, if_scores, fused = _evaluation_case()
    results = evaluate_methods(data, threshold, if_scores, fused, config)
    event = results["fused"]["event"]
    assert event["detected_events"] == 1
    assert event["total_events"] == 1
    assert event["mean_delay_rows"] == -1.0
    assert event["false_incidents"] == 1
    assert event["by_fault"]["overheat"]["detected_events"] == 1
    assert event["by_fault"]["overheat"]["mean_delay_rows"] == -1.0
    incidents = build_incidents(data, threshold.join(fused.drop(columns="if_score")), config)
    assert len(incidents) == 2


def test_evl_03_group_and_fault_recall_are_hand_computable() -> None:
    """T-EVL-03: per-fault and visibility-group recall use evaluation labels."""
    config = load_config("config.yaml")
    data = pd.DataFrame(
        {
            "label": ["abnormal"] * 6 + ["normal"],
            "fault_type": [
                "overheat",
                "overheat",
                "pressure_spike",
                "sensor_stuck",
                "sensor_stuck",
                "variance_burst",
                "normal",
            ],
            "unscorable": [False] * 7,
        }
    )
    predicted = pd.Series([True, False, True, True, False, False, True])
    faults, groups = _fault_metrics(data, predicted, config)
    assert faults["overheat"] == 0.5
    assert faults["pressure_spike"] == 1.0
    assert faults["sensor_stuck"] == 0.5
    assert groups["threshold_visible"] == 2 / 3
    assert groups["threshold_blind"] == 1 / 3


def test_robustness_uses_configured_unseen_seeds() -> None:
    """D4 stability evaluation reports per-seed F1 and aggregate statistics."""
    config = load_config("config.yaml")
    config.eval.robustness_seed_start = 3
    config.eval.robustness_seed_count = 2
    result = evaluate_robustness(config)
    assert result["seeds"] == [3, 4]
    assert len(result["f1_by_seed"]) == 2
    assert result["f1_mean"] == sum(result["f1_by_seed"]) / 2
    assert result["f1_std"] >= 0


def test_ablation_evaluation_reports_all_six_methods() -> None:
    """D4 ablation output covers the three base methods and three ablations."""
    result = evaluate_ablations(load_config("config.yaml"))
    assert set(result) == {
        "threshold_only",
        "if_only",
        "fused_max",
        "fused_weighted",
        "without_rolling_features",
        "without_hard_breach_floor",
    }
    assert all("row" in metrics and "event" in metrics for metrics in result.values())
    weighted = result["fused_weighted"]
    assert weighted["alert_threshold"] != load_config("config.yaml").detector.alert_threshold
    assert weighted["row"] != result["threshold_only"]["row"]


def test_prompt_versions_skip_live_calls_when_ollama_is_disabled() -> None:
    """Prompt versions are listed as pending instead of claiming unrun comparisons."""
    config = load_config("config.yaml")
    config.agent.use_ollama = False
    result = evaluate_prompt_versions(config)
    assert result["status"] == "skipped"
    assert set(result["versions"]) == {"advisor_v1", "advisor_v2", "advisor_v3"}
    assert all(item["human_score"] is None for item in result["versions"].values())


def test_prompt_versions_compare_same_fixed_incidents_with_mock_ollama(monkeypatch) -> None:
    """Prompt comparison measures JSON and raw SOP validity on one fixed sample."""
    config = load_config("config.yaml")
    config.agent.use_ollama = True
    config.agent.prompt_eval_events = 3
    calls = 0

    class Response:
        def __init__(self, body: dict[str, Any]) -> None:
            self.body = body

        def __enter__(self) -> "Response":
            return self

        def __exit__(self, *args: Any) -> None:
            return None

        def read(self) -> bytes:
            return json.dumps(self.body).encode()

    def fake_urlopen(request: Any, timeout: int) -> Response:
        nonlocal calls
        calls += 1
        payload = json.loads(request.data)
        user_context = json.loads(payload["messages"][1]["content"])
        assert len(user_context["context"]["recent_readings"]) == config.agent.recent_readings
        assert set(user_context["context"]["sensor_stats"]) == {"temp", "pressure", "vibration"}
        sop_refs = [item["id"] for item in user_context["sops"][:1]]
        answer = {
            "probable_cause": "Possible equipment issue",
            "actions": ["Inspect the affected equipment"],
            "urgency": "Review",
            "sop_refs": sop_refs,
            "confidence": 0.6,
        }
        return Response({"message": {"content": json.dumps(answer)}})

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    result = evaluate_prompt_versions(config)
    assert result["status"] == "completed"
    assert calls == config.agent.prompt_eval_events * len(config.agent.prompt_versions)
    for metrics in result["versions"].values():
        assert metrics["sample_size"] == config.agent.prompt_eval_events
        assert metrics["json_valid_rate"] == 1.0
        assert metrics["first_attempt_json_valid_rate"] == 1.0
        assert metrics["mean_attempts"] == 1.0
        assert metrics["schema_valid_rate"] == 1.0
        assert metrics["sop_reference_accuracy"] == 1.0
        assert metrics["human_score"] is None
