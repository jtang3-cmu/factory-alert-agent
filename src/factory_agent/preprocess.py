"""Causal sensor cleaning and baseline-normalized feature construction."""

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from factory_agent.config import Config, FaultName
from factory_agent.generator import FAULT_NAMES, SENSORS

FAULT_GROUPS: dict[str, tuple[FaultName, ...]] = {
    "threshold_visible": ("overheat", "pressure_spike", "bearing_wear"),
    "threshold_blind": ("sensor_stuck", "multi_drift", "variance_burst"),
}


def preprocess_sensor_data(
    frame: pd.DataFrame, config: Config, quality_path: str | Path | None = None
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Clean sensor rows, build causal features, and report data quality."""
    required = {"timestamp", *SENSORS, "label", "fault_type"}
    missing_columns = required.difference(frame.columns)
    if missing_columns:
        raise ValueError(f"missing required columns: {sorted(missing_columns)}")
    data = frame.copy()
    data["timestamp"] = pd.to_datetime(data["timestamp"], errors="raise")
    for column in ("label", "fault_type"):
        if not data[column].map(lambda value: isinstance(value, str)).all():
            raise ValueError(f"{column} must contain strings")
    if not data["label"].isin({"normal", "abnormal"}).all():
        raise ValueError("label values must be 'normal' or 'abnormal'")
    valid_faults = {"normal", *FAULT_NAMES}
    if not data["fault_type"].isin(valid_faults).all():
        raise ValueError("fault_type contains an unsupported fault name")
    data = (
        data.sort_values("timestamp")
        .drop_duplicates("timestamp", keep="first")
        .reset_index(drop=True)
    )
    if len(data) <= config.data.baseline_rows:
        raise ValueError("data must contain more rows than data.baseline_rows")

    timestamps = data["timestamp"]
    expected_delta = pd.Timedelta(minutes=config.data.interval_minutes)
    regular_intervals = bool(timestamps.diff().dropna().eq(expected_delta).all())
    numeric = data.loc[:, SENSORS].apply(pd.to_numeric, errors="raise")
    error_counts = numeric.eq(config.data.error_code).sum().astype(int).to_dict()
    missing_counts = numeric.isna().sum().astype(int).to_dict()
    clean = numeric.replace(config.data.error_code, np.nan).ffill(
        limit=config.preprocess.ffill_limit
    )
    unresolved_counts = clean.isna().sum().astype(int).to_dict()
    unresolved_rows = clean.isna().any(axis=1)
    warmup_rows = min(max(config.preprocess.rolling_window - 1, 1), len(data))
    unscorable = unresolved_rows.copy()
    unscorable.iloc[:warmup_rows] = True

    baseline_index = pd.RangeIndex(warmup_rows, config.data.baseline_rows)
    usable_baseline = ~unscorable.iloc[baseline_index].to_numpy()
    baseline_rows = clean.iloc[baseline_index].loc[usable_baseline]
    if baseline_rows.empty:
        raise ValueError("baseline has no scorable rows after warmup and imputation")

    features: dict[str, pd.Series] = {}
    for sensor in SENSORS:
        baseline_values = baseline_rows[sensor]
        sensor_mean = float(baseline_values.mean())
        sensor_scale = float(baseline_values.std(ddof=0)) or 1.0
        z_values = (clean[sensor] - sensor_mean) / sensor_scale
        rolling_raw = (
            clean[sensor]
            .rolling(config.preprocess.rolling_window, min_periods=config.preprocess.rolling_window)
            .std(ddof=0)
        )
        rolling_baseline = rolling_raw.iloc[baseline_index].loc[usable_baseline]
        rolling_mean = float(rolling_baseline.mean())
        rolling_scale = float(rolling_baseline.std(ddof=0)) or 1.0
        delta = clean[sensor].diff()
        delta_baseline = delta.iloc[baseline_index].loc[usable_baseline]
        delta_mean = float(delta_baseline.mean())
        delta_scale = float(delta_baseline.std(ddof=0)) or 1.0
        features[f"z_{sensor}"] = z_values
        features[f"rstd_{sensor}"] = (rolling_raw - rolling_mean) / rolling_scale
        features[f"delta_{sensor}"] = (delta - delta_mean) / delta_scale
        features[f"rstd_raw_{sensor}"] = rolling_raw

    feature_frame = pd.DataFrame(features, index=data.index).replace([np.inf, -np.inf], 0.0)
    feature_columns = [
        f"{prefix}_{sensor}" for prefix in ("z", "rstd", "delta") for sensor in SENSORS
    ]
    feature_frame.loc[:, feature_columns] = feature_frame.loc[:, feature_columns].fillna(0.0)
    feature_frame.loc[:, [f"rstd_raw_{sensor}" for sensor in SENSORS]] = feature_frame.loc[
        :, [f"rstd_raw_{sensor}" for sensor in SENSORS]
    ].fillna(0.0)
    output = pd.concat([data, clean.add_suffix("_clean"), feature_frame], axis=1)
    output["unscorable"] = unscorable

    fault_counts_series = (
        data["fault_type"].value_counts().reindex(["normal", *FAULT_NAMES], fill_value=0)
    )
    fault_counts = {str(key): int(value) for key, value in fault_counts_series.items()}
    group_counts = {
        group: sum(fault_counts[name] for name in faults) for group, faults in FAULT_GROUPS.items()
    }
    quality: dict[str, Any] = {
        "total_rows": int(len(data)),
        "missing_by_column": {str(key): int(value) for key, value in frame.isna().sum().items()},
        "error_codes_by_sensor": error_counts,
        "imputed_by_sensor": {
            sensor: int(missing_counts[sensor] + error_counts[sensor] - unresolved_counts[sensor])
            for sensor in SENSORS
        },
        "unresolved_by_sensor": unresolved_counts,
        "unscorable_rows": int(unscorable.sum()),
        "fault_counts": fault_counts,
        "fault_proportions": {name: count / len(data) for name, count in fault_counts.items()},
        "fault_group_counts": group_counts,
        "fault_group_proportions": {
            group: count / len(data) for group, count in group_counts.items()
        },
        "regular_intervals": regular_intervals,
    }
    if quality_path is not None:
        target = Path(quality_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(quality, indent=2, ensure_ascii=False), encoding="utf-8")
    return output, quality
