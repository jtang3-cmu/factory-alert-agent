"""Streaming replay tests for the D3 online detector."""

import numpy as np
import pandas as pd

from factory_agent.config import Config, load_config
from factory_agent.detector import (
    FEATURE_COLUMNS,
    IForestModel,
    fit_iforest,
    fuse,
    iforest_scores,
    threshold_check,
)
from factory_agent.generator import generate_sensor_data
from factory_agent.incidents import build_incidents
from factory_agent.online import OnlineDetector
from factory_agent.preprocess import preprocess_sensor_data


def _prepared() -> tuple[Config, pd.DataFrame, IForestModel]:
    """Build deterministic preprocessed data and a frozen baseline model."""
    cfg = load_config("config.yaml")
    raw = generate_sensor_data(cfg)
    processed, _ = preprocess_sensor_data(raw, cfg)
    baseline_mask = (processed.index < cfg.data.baseline_rows) & ~processed["unscorable"]
    model = fit_iforest(processed.loc[baseline_mask, list(FEATURE_COLUMNS)], cfg)
    return cfg, processed, model


def test_online_scores_match_batch_and_final_incidents() -> None:
    """T-STR-01: row scores, alert flags, and closed incidents match batch output."""
    cfg, processed, model = _prepared()
    scoring_data = processed.copy()
    start = cfg.data.baseline_rows
    scoring_data.loc[scoring_data.index < start, "unscorable"] = True
    rule = threshold_check(scoring_data, cfg)
    scores = iforest_scores(model, scoring_data)
    batch = fuse(rule, scores, cfg)
    batch_scored = rule.join(batch.drop(columns="if_score"))
    expected_incidents = build_incidents(scoring_data, batch_scored, cfg)

    online = OnlineDetector(model, cfg)
    closed = []
    actual_scores = []
    for row in processed.iloc[cfg.data.baseline_rows :].to_dict(orient="records"):
        events = online.update(row)
        actual_scores.append(events[0])
        closed.extend(event["incident"] for event in events if event["event"] == "incident_closed")
    closed.extend(event["incident"] for event in online.close())

    np.testing.assert_allclose(
        [item["fused_score"] for item in actual_scores],
        batch["fused_score"].iloc[start:].to_numpy(),
        rtol=0,
        atol=1e-9,
    )
    assert [item["is_alert"] for item in actual_scores] == batch["is_alert"].iloc[start:].tolist()
    assert [item["alert_type"] for item in actual_scores] == batch["alert_type"].iloc[
        start:
    ].tolist()
    assert [item.to_dict() for item in closed] == [item.to_dict() for item in expected_incidents]


def test_online_closes_after_configured_non_alert_gap() -> None:
    """T-STR-02: incident close is emitted after incident_gap + 1 clear rows."""
    cfg, processed, model = _prepared()
    alert_row = processed.iloc[cfg.data.baseline_rows].to_dict()
    alert_row["temp_clean"] = cfg.abnormal_threshold["temp_high"] + 1
    alert_row["unscorable"] = False
    clear_row = alert_row.copy()
    clear_row["temp_clean"] = float(cfg.normal_range["temp"][0])
    online = OnlineDetector(model, cfg)
    online.update(alert_row)
    closes = []
    for _ in range(cfg.detector.incident_gap):
        closes.extend(online.update(clear_row))
    assert not any(event["event"] == "incident_closed" for event in closes)
    closes.extend(online.update(clear_row))
    assert any(event["event"] == "incident_closed" for event in closes)


def test_online_unscorable_row_does_not_alert() -> None:
    """T-STR-03: unscorable rows are marked unscored and cannot alert."""
    cfg, processed, model = _prepared()
    row = processed.iloc[cfg.data.baseline_rows].to_dict()
    row["unscorable"] = True
    events = OnlineDetector(model, cfg).update(row)
    assert events[0]["scored"] is False
    assert events[0]["is_alert"] is False
    assert events[0]["fused_score"] is None


def test_online_incident_matches_batch_when_trend_history_has_gaps() -> None:
    """T-STR-01: bounded incident history still reaches trend_window valid readings."""
    cfg, processed, model = _prepared()
    start = cfg.data.baseline_rows
    data = processed.copy()
    data.loc[data.index < start, "unscorable"] = True
    rule = threshold_check(data, cfg)
    batch = fuse(rule, iforest_scores(model, data), cfg)
    target = next(
        item
        for item in build_incidents(data, rule.join(batch.drop(columns="if_score")), cfg)
        if item.eta_minutes is not None and item.dominant_sensor is not None
    )
    first_row = int(data.index[data["timestamp"] == target.start][0])
    gap_rows = list(range(first_row - cfg.detector.trend_window // 2, first_row))
    data.loc[gap_rows, f"{target.dominant_sensor}_clean"] = np.nan

    rule = threshold_check(data, cfg)
    batch = fuse(rule, iforest_scores(model, data), cfg)
    expected = build_incidents(data, rule.join(batch.drop(columns="if_score")), cfg)
    online = OnlineDetector(model, cfg)
    closed = []
    for row in data.iloc[start:].to_dict(orient="records"):
        events = online.update(row)
        closed.extend(event["incident"] for event in events if event["event"] == "incident_closed")
    closed.extend(event["incident"] for event in online.close())
    assert any(item.eta_minutes is not None for item in expected)
    assert [item.to_dict() for item in closed] == [item.to_dict() for item in expected]
