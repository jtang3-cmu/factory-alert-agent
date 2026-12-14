"""Incident aggregation, post-detection hints, and breach ETA estimates."""

from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import Any

import numpy as np
import pandas as pd

from factory_agent.config import Config, SensorName

SENSORS: tuple[SensorName, ...] = ("temp", "pressure", "vibration")


@dataclass
class Incident:
    """Aggregated alert event with explainability fields."""

    incident_id: str
    start: Any
    end: Any
    n_rows: int
    peak_score: float
    alert_type: str
    escalated: bool
    has_hard_breach: bool
    contributions: dict[str, float]
    affected_sensors: list[SensorName]
    dominant_sensor: SensorName | None
    fault_hint: str
    eta_minutes: float | None

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable mapping."""
        return asdict(self)


def eta_to_breach(
    series: pd.Series, threshold: float, window: int, interval_min: float
) -> float | None:
    """Estimate minutes to an upper threshold from a trailing linear trend."""
    values = pd.to_numeric(series, errors="coerce").dropna().tail(window).to_numpy(dtype=float)
    if len(values) < 2 or values[-1] >= threshold or interval_min <= 0:
        return None
    time_steps = np.arange(len(values), dtype=float)
    slope = float(np.polyfit(time_steps, values, 1)[0])
    if slope <= 0:
        return None
    return float((threshold - values[-1]) / slope * interval_min)


def _contributions(segment: pd.DataFrame) -> dict[str, float]:
    """Calculate normalized sensor contribution shares from causal features."""
    contributions: dict[str, float] = {}
    for sensor in SENSORS:
        feature_columns = [f"{prefix}_{sensor}" for prefix in ("z", "rstd", "delta")]
        values = segment.loc[:, feature_columns].abs().clip(upper=6.0).max(axis=1)
        contributions[sensor] = float(values.mean()) if not values.empty else 0.0
    total = sum(contributions.values())
    if total > 0:
        return {sensor: value / total for sensor, value in contributions.items()}
    return {sensor: 0.0 for sensor in SENSORS}


def _fault_hint(
    segment: pd.DataFrame,
    contributions: dict[str, float],
    affected: Sequence[SensorName],
    dominant: SensorName | None,
    hard_breach: bool,
    cfg: Config,
) -> str:
    """Apply post-detection incident classification without changing alerts."""
    raw_columns = [f"rstd_raw_{sensor}" for sensor in SENSORS]
    if all(column in segment.columns for column in raw_columns):
        flat = segment.loc[:, raw_columns].lt(cfg.detector.flatline_eps).all(axis=1)
        if not flat.empty and float(flat.mean()) >= 0.8:
            return "sensor_stuck"
    if not hard_breach:
        for sensor in SENSORS:
            column = f"rstd_{sensor}"
            if column in segment and float(segment[column].mean()) >= cfg.detector.burst_rstd_z:
                return "variance_burst"
        if len(affected) >= 2:
            return "multi_drift"
        return "unknown"
    if dominant == "temp":
        return "overheat"
    if dominant == "pressure":
        return "pressure_spike"
    if dominant == "vibration":
        return "bearing_wear"
    return "unknown"


def _incident_for_range(
    df: pd.DataFrame, scored: pd.DataFrame, start: int, end: int, number: int, cfg: Config
) -> Incident:
    """Build one incident from an inclusive row range."""
    segment = df.iloc[start : end + 1]
    score_segment = scored.iloc[start : end + 1]
    contributions = _contributions(segment)
    affected = [
        sensor for sensor in SENSORS if contributions[sensor] >= cfg.detector.affected_share
    ]
    hard_breach = bool(score_segment["hard_breach"].astype(bool).any())
    breach_sensors = [
        sensor
        for sensor in SENSORS
        if f"breach_{sensor}" in score_segment
        and score_segment[f"breach_{sensor}"].astype(bool).any()
    ]
    candidates: list[SensorName] = (
        breach_sensors if hard_breach and breach_sensors else list(SENSORS)
    )
    dominant: SensorName | None = None
    if candidates:
        dominant_candidate = candidates[0]
        for sensor in candidates[1:]:
            if contributions[sensor] > contributions[dominant_candidate]:
                dominant_candidate = sensor
        dominant = dominant_candidate
    alert_types = score_segment.loc[score_segment["is_alert"], "alert_type"].dropna().tolist()
    alert_type = "BREACH" if "BREACH" in alert_types else "PATTERN"
    escalated = bool(
        score_segment.get("escalated", pd.Series(False, index=score_segment.index)).any()
    )
    hint = _fault_hint(segment, contributions, affected, dominant, hard_breach, cfg)
    eta = None
    if not hard_breach and dominant is not None:
        sensor_values = df[f"{dominant}_clean"] if f"{dominant}_clean" in df else df[dominant]
        trend = sensor_values.iloc[: start + 1]
        eta = eta_to_breach(
            trend,
            cfg.abnormal_threshold[f"{dominant}_high"],
            cfg.detector.trend_window,
            cfg.data.interval_minutes,
        )
    timestamps = df["timestamp"] if "timestamp" in df else pd.Series(df.index, index=df.index)
    return Incident(
        incident_id=f"INC-{number:04d}",
        start=timestamps.iloc[start],
        end=timestamps.iloc[end],
        n_rows=end - start + 1,
        peak_score=float(score_segment["fused_score"].max()),
        alert_type=alert_type,
        escalated=escalated,
        has_hard_breach=hard_breach,
        contributions=contributions,
        affected_sensors=affected,
        dominant_sensor=dominant,
        fault_hint=hint,
        eta_minutes=eta,
    )


def build_incidents(df: pd.DataFrame, scored: pd.DataFrame, cfg: Config) -> list[Incident]:
    """Merge alert rows separated by at most incident_gap non-alert rows."""
    if len(df) != len(scored):
        raise ValueError("data and scored rows must have equal length")
    required = {"is_alert", "fused_score", "alert_type", "hard_breach"}
    missing = required.difference(scored.columns)
    if missing:
        raise ValueError(f"scored data is missing columns: {sorted(missing)}")
    alert_positions = np.flatnonzero(scored["is_alert"].fillna(False).to_numpy(dtype=bool))
    if len(alert_positions) == 0:
        return []
    ranges: list[tuple[int, int]] = []
    start = previous = int(alert_positions[0])
    for position_value in alert_positions[1:]:
        position = int(position_value)
        if position - previous - 1 > cfg.detector.incident_gap:
            ranges.append((start, previous))
            start = position
        previous = position
    ranges.append((start, previous))
    return [
        _incident_for_range(df, scored, start, end, number, cfg)
        for number, (start, end) in enumerate(ranges, start=1)
    ]
