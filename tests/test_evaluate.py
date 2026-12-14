"""Tests for row, event, group, and development threshold evaluation."""

import pandas as pd

from factory_agent.config import load_config
from factory_agent.detector import threshold_check
from factory_agent.evaluate import _fault_metrics, _row_metrics, evaluate_methods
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
