"""Tests for strict threshold checks, IF scoring, fusion, and model persistence."""

from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import pytest
from pydantic import ValidationError

from factory_agent.config import Config, load_config
from factory_agent.detector import (
    FEATURE_COLUMNS,
    fit_iforest,
    fuse,
    iforest_scores,
    load_iforest,
    save_iforest,
    threshold_check,
)
from factory_agent.generator import generate_sensor_data
from factory_agent.preprocess import preprocess_sensor_data


def test_det_01_thresholds_are_strict_and_vibration_has_no_low_breach() -> None:
    """T-DET-01: only strict题目門檻 breaches score as rules."""
    config = load_config("config.yaml")
    frame = pd.DataFrame(
        {
            "temp": [52.0, 52.0001, 43.0, 42.9999],
            "pressure": [1.08, 1.0801, 0.97, 0.9699],
            "vibration": [0.07, 0.0701, 0.0, 0.02],
        }
    )
    result = threshold_check(frame, config)
    assert result["rule_score"].tolist() == [0.0, 1.0, 0.0, 1.0]
    assert not result.loc[2, "breach_vibration"]


def test_det_02_any_sensor_breach_sets_binary_rule_score() -> None:
    """T-DET-02: hard breach is the union of sensor breaches."""
    config = load_config("config.yaml")
    frame = pd.DataFrame(
        {"temp": [47.0, 53.0], "pressure": [1.02, 1.02], "vibration": [0.03, 0.03]}
    )
    result = threshold_check(frame, config)
    assert result["hard_breach"].tolist() == [False, True]
    assert set(result["rule_score"].unique()) <= {0.0, 1.0}


def test_det_03_pattern_shapes_have_no_rule_specific_breach(tmp_path: Path) -> None:
    """T-DET-03: flatline and variance patterns do not activate threshold rules."""
    config = load_config("config.yaml")
    raw = generate_sensor_data(config, tmp_path / "data.csv")
    baseline_frame, _ = preprocess_sensor_data(raw, config)
    baseline = baseline_frame.loc[
        (baseline_frame.index < config.data.baseline_rows) & ~baseline_frame["unscorable"],
        list(FEATURE_COLUMNS),
    ]
    model = fit_iforest(baseline, config)
    base = raw.iloc[: config.data.baseline_rows].copy()
    start = base["timestamp"].iloc[-1] + pd.Timedelta(minutes=config.data.interval_minutes)
    pattern_rows: list[pd.DataFrame] = []
    for fault in ("sensor_stuck", "variance_burst"):
        values: dict[str, list[float] | pd.Series] = {}
        for sensor in ("temp", "pressure", "vibration"):
            lower, upper = config.normal_range[sensor]
            low_value = lower + (upper - lower) * 0.1
            high_value = upper - (upper - lower) * 0.1
            values[sensor] = (
                [low_value] * config.preprocess.rolling_window * 2
                if fault == "sensor_stuck"
                else [
                    low_value if position % 2 == 0 else high_value
                    for position in range(config.preprocess.rolling_window * 2)
                ]
            )
        event_rows = pd.DataFrame(values)
        event_rows.insert(
            0,
            "timestamp",
            pd.date_range(
                start, periods=len(event_rows), freq=f"{config.data.interval_minutes}min"
            ),
        )
        event_rows["label"] = "abnormal"
        event_rows["fault_type"] = fault
        pattern_rows.append(event_rows)
        start = event_rows["timestamp"].iloc[-1] + pd.Timedelta(
            minutes=config.data.min_event_gap + config.data.interval_minutes
        )
    synthetic = pd.concat([base, *pattern_rows], ignore_index=True)
    frame, _ = preprocess_sensor_data(synthetic, config)
    result = threshold_check(frame, config)
    assert not result["hard_breach"].any()
    assert result["rule_score"].eq(0.0).all()
    blind_scores = iforest_scores(model, frame)
    for fault in ("sensor_stuck", "variance_burst"):
        scores = blind_scores.loc[frame["fault_type"].eq(fault)]
        assert scores.max() >= config.detector.alert_threshold


def test_det_04_if_scores_are_calibrated_and_model_roundtrips(tmp_path: Path) -> None:
    """T-DET-04: calibrated scores lie in range and baseline q99 maps to 0.5."""
    config = load_config("config.yaml")
    raw = generate_sensor_data(config, tmp_path / "data.csv")
    processed, _ = preprocess_sensor_data(raw, config)
    baseline = processed.loc[
        (processed.index < config.data.baseline_rows) & ~processed["unscorable"],
        list(FEATURE_COLUMNS),
    ]
    model = fit_iforest(baseline, config)
    scores = iforest_scores(model, processed)
    assert scores.dropna().between(0.0, 1.0).all()
    baseline_scores = iforest_scores(model, baseline)
    assert np.quantile(baseline_scores, 0.99) == pytest.approx(0.5, abs=1e-9)
    saved = tmp_path / "detector.joblib"
    save_iforest(model, saved)
    restored = load_iforest(saved)
    pd.testing.assert_series_equal(scores, iforest_scores(restored, processed))
    unscorable = processed.assign(unscorable=True)
    assert iforest_scores(model, unscorable).isna().all()
    invalid_model = tmp_path / "invalid.joblib"
    joblib.dump({}, invalid_model)
    with pytest.raises(ValueError, match="IForestModel"):
        load_iforest(invalid_model)


def test_det_04_fit_rejects_empty_nonfinite_and_incomplete_features() -> None:
    """T-DET-04: model fitting rejects invalid baseline feature matrices."""
    config = load_config("config.yaml")
    with pytest.raises(ValueError, match="missing detector features"):
        fit_iforest(pd.DataFrame({"z_temp": [0.0]}), config)
    with pytest.raises(ValueError, match="no scorable"):
        fit_iforest(pd.DataFrame(columns=FEATURE_COLUMNS), config)
    invalid = pd.DataFrame({column: [np.nan] for column in FEATURE_COLUMNS})
    with pytest.raises(ValueError, match="must be finite"):
        fit_iforest(invalid, config)


def test_det_05_max_fusion_and_alert_types() -> None:
    """T-DET-05/T-DET-08: max fusion preserves breach floor and alert types."""
    config = load_config("config.yaml")
    rule = pd.DataFrame(
        {
            "hard_breach": [True, False, False],
            "rule_score": [1.0, 0.0, 0.0],
            "unscorable": [False, False, False],
        }
    )
    scores = pd.Series([0.1, 0.8, 0.1], index=rule.index)
    result = fuse(rule, scores, config)
    assert result.loc[0, "fused_score"] >= config.detector.hard_breach_floor
    assert result.loc[1, "fused_score"] == scores.loc[1]
    assert result["alert_type"].tolist() == ["BREACH", "PATTERN", None]


def test_det_06_detector_ignores_evaluation_columns() -> None:
    """T-DET-06: removing label and fault_type does not change threshold outputs."""
    config = load_config("config.yaml")
    frame = pd.DataFrame(
        {
            "temp": [53.0, 47.0],
            "pressure": [1.02, 1.02],
            "vibration": [0.03, 0.03],
            "label": ["normal", "abnormal"],
            "fault_type": ["sensor_stuck", "overheat"],
        }
    )
    with_labels = threshold_check(frame, config)
    without_labels = threshold_check(frame.drop(columns=["label", "fault_type"]), config)
    pd.testing.assert_frame_equal(with_labels, without_labels)


def test_det_07_weighted_fusion_and_invalid_mode() -> None:
    """T-DET-07: weighted fusion follows configured weights; bad mode is rejected."""
    config = load_config("config.yaml")
    weighted_detector = config.detector.model_copy(update={"fusion": "weighted"})
    weighted_config = config.model_copy(update={"detector": weighted_detector})
    rule = pd.DataFrame(
        {"hard_breach": [False, True], "rule_score": [0.0, 1.0], "unscorable": [False, False]}
    )
    result = fuse(rule, pd.Series([0.6, 0.1]), weighted_config)
    assert result.loc[0, "fused_score"] == pytest.approx(0.3)
    assert result.loc[1, "fused_score"] >= config.detector.hard_breach_floor
    raw = config.model_dump()
    raw["detector"]["fusion"] = "average"
    with pytest.raises(ValidationError, match="fusion"):
        Config.model_validate(raw)


def test_det_08_unscorable_rows_are_not_alerts() -> None:
    """T-DET-08: unscorable rows do not produce a score or alert type."""
    config = load_config("config.yaml")
    rule = pd.DataFrame({"hard_breach": [True], "rule_score": [1.0], "unscorable": [True]})
    result = fuse(rule, pd.Series([np.nan]), config)
    assert not result.loc[0, "scored"]
    assert not result.loc[0, "is_alert"]
    assert result.loc[0, "alert_type"] is None


def test_det_09_escalation_marks_persistent_pattern_without_retyping() -> None:
    """T-DET-09: persistent patterns gain escalation metadata but remain PATTERN."""
    config = load_config("config.yaml")
    detector = config.detector.model_copy(update={"pattern_escalate_rows": 2})
    config = config.model_copy(update={"detector": detector})
    rule = pd.DataFrame(
        {
            "hard_breach": [False, False, False, False],
            "rule_score": [0.0, 0.0, 0.0, 0.0],
            "unscorable": [False, False, False, False],
        }
    )
    result = fuse(rule, pd.Series([0.8, 0.8, 0.8, 0.1]), config)
    assert result["alert_type"].tolist() == ["PATTERN", "PATTERN", "PATTERN", None]
    assert result["escalated"].tolist() == [False, False, True, False]
