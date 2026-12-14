"""Tests for alert grouping, event hints, and ETA calculations."""

from typing import Literal

import numpy as np
import pandas as pd
import pytest

from factory_agent.config import load_config
from factory_agent.incidents import build_incidents, eta_to_breach

Sensor = Literal["temp", "pressure", "vibration"]


def _incident_frame(
    rows: int = 7, breach_sensor: Sensor | None = None, hint: str = "unknown"
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Create synthetic causal features and scored alert rows."""
    frame = pd.DataFrame(
        {
            "timestamp": pd.date_range("2024-01-01", periods=rows, freq="min"),
            "temp": np.full(rows, 47.0),
            "pressure": np.full(rows, 1.02),
            "vibration": np.full(rows, 0.03),
            "temp_clean": np.full(rows, 47.0),
            "pressure_clean": np.full(rows, 1.02),
            "vibration_clean": np.full(rows, 0.03),
        }
    )
    for sensor in ("temp", "pressure", "vibration"):
        frame[f"z_{sensor}"] = 0.1
        frame[f"rstd_{sensor}"] = 0.1
        frame[f"delta_{sensor}"] = 0.1
        frame[f"rstd_raw_{sensor}"] = 0.1
    scored = pd.DataFrame(
        {
            "is_alert": [True] * rows,
            "fused_score": [0.9] * rows,
            "alert_type": ["BREACH" if breach_sensor else "PATTERN"] * rows,
            "escalated": [False] * rows,
            "hard_breach": [breach_sensor is not None] * rows,
            "breach_temp": [breach_sensor == "temp"] * rows,
            "breach_pressure": [breach_sensor == "pressure"] * rows,
            "breach_vibration": [breach_sensor == "vibration"] * rows,
        }
    )
    if hint == "sensor_stuck":
        for sensor in ("temp", "pressure", "vibration"):
            frame[f"rstd_raw_{sensor}"] = 0.0
    if hint == "variance_burst":
        frame["rstd_temp"] = 4.0
    if hint == "multi_drift":
        frame["z_temp"] = 2.0
        frame["z_pressure"] = 2.0
    if breach_sensor:
        frame[f"{breach_sensor}_clean"] = {
            "temp": 53.0,
            "pressure": 1.1,
            "vibration": 0.08,
        }[breach_sensor]
    return frame, scored


def test_inc_01_alert_rows_merge_at_gap_and_split_above_gap() -> None:
    """T-INC-01: alert gaps at the limit merge; larger gaps create new incidents."""
    config = load_config("config.yaml")
    frame, scored = _incident_frame()
    scored["is_alert"] = [True, False, True, False, False, False, True]
    scored["alert_type"] = scored["is_alert"].map(lambda active: "PATTERN" if active else None)
    incidents = build_incidents(frame, scored, config)
    assert len(incidents) == 2
    assert incidents[0].n_rows == 3
    assert incidents[0].incident_id == "INC-0001"
    assert incidents[0].to_dict()["alert_type"] == "PATTERN"
    assert build_incidents(frame, scored.assign(is_alert=False), config) == []


def test_inc_02_fault_hints_and_dominant_sensor_cover_six_cases() -> None:
    """T-INC-02: fault hints and dominant sensors match six synthetic patterns."""
    config = load_config("config.yaml")
    cases: list[tuple[str, Sensor | None, str]] = [
        ("sensor_stuck", None, "sensor_stuck"),
        ("variance_burst", None, "variance_burst"),
        ("multi_drift", None, "multi_drift"),
        ("overheat", "temp", "overheat"),
        ("pressure_spike", "pressure", "pressure_spike"),
        ("bearing_wear", "vibration", "bearing_wear"),
    ]
    for expected_sensor, breach_sensor, expected_hint in cases:
        frame, scored = _incident_frame(breach_sensor=breach_sensor, hint=expected_hint)
        if breach_sensor:
            scored[f"breach_{breach_sensor}"] = True
        incident = build_incidents(frame, scored, config)[0]
        assert incident.fault_hint == expected_hint
        if expected_sensor in {"temp", "pressure", "vibration"}:
            assert incident.dominant_sensor == expected_sensor


def test_inc_03_eta_matches_linear_trend_and_handles_no_trend() -> None:
    """T-INC-03: 50°C at +0.5°C/min reaches 52°C in four minutes."""
    rising = pd.Series([48.0, 48.5, 49.0, 49.5, 50.0])
    assert eta_to_breach(rising, 52.0, 10, 1.0) == pytest.approx(4.0, abs=0.05)
    assert eta_to_breach(pd.Series([50.0, 49.0, 48.0]), 52.0, 10, 1.0) is None
    assert eta_to_breach(pd.Series([51.0, 52.0]), 52.0, 10, 1.0) is None
