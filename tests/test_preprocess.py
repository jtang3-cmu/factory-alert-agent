"""Tests for preprocessing and baseline-only feature scaling."""

from pathlib import Path

import numpy as np

from factory_agent.config import load_config
from factory_agent.generator import SENSORS, generate_sensor_data
from factory_agent.preprocess import preprocess_sensor_data


def test_pre_01_error_codes_are_cleaned_and_imputed(tmp_path: Path) -> None:
    """T-PRE-01: configured error codes are counted, removed, and imputed."""
    config = load_config("config.yaml")
    frame = generate_sensor_data(config, tmp_path / "data.csv")
    row = config.data.baseline_rows + 1
    frame.loc[row, "temp"] = config.data.error_code
    quality_path = tmp_path / "quality.json"
    processed, quality = preprocess_sensor_data(frame, config, quality_path)
    assert sum(quality["error_codes_by_sensor"].values()) > 0
    assert processed.loc[row, "temp_clean"] == processed.loc[row - 1, "temp"]
    assert quality_path.exists()


def test_pre_02_feature_matrix_is_finite(tmp_path: Path) -> None:
    """T-PRE-02: all nine generated features contain finite values."""
    config = load_config("config.yaml")
    frame = generate_sensor_data(config, tmp_path / "data.csv")
    processed, _ = preprocess_sensor_data(frame, config)
    features = [f"{prefix}_{sensor}" for prefix in ("z", "rstd", "delta") for sensor in SENSORS]
    scorable = ~processed["unscorable"]
    assert np.isfinite(processed.loc[scorable, features].to_numpy()).all()
    assert all(f"rstd_raw_{sensor}" not in features for sensor in SENSORS)


def test_pre_03_nonbaseline_changes_do_not_change_baseline_features(tmp_path: Path) -> None:
    """T-PRE-03: baseline-derived feature parameters ignore later rows."""
    config = load_config("config.yaml")
    frame = generate_sensor_data(config, tmp_path / "data.csv")
    changed = frame.copy()
    changed.loc[config.data.baseline_rows :, "temp"] = 10_000.0
    first, _ = preprocess_sensor_data(frame, config)
    second, _ = preprocess_sensor_data(changed, config)
    columns = ["z_temp", "rstd_temp", "delta_temp"]
    np.testing.assert_allclose(
        first.loc[: config.data.baseline_rows - 1, columns],
        second.loc[: config.data.baseline_rows - 1, columns],
    )


def test_pre_04_forward_fill_respects_limit_without_interpolation(tmp_path: Path) -> None:
    """T-PRE-04: values beyond the forward-fill limit stay missing and unscorable."""
    config = load_config("config.yaml")
    frame = generate_sensor_data(config, tmp_path / "data.csv")
    start = config.data.baseline_rows + 30
    frame.loc[start : start + config.preprocess.ffill_limit + 1, "temp"] = np.nan
    processed, _ = preprocess_sensor_data(frame, config)
    assert (
        processed.loc[start : start + config.preprocess.ffill_limit - 1, "temp_clean"].notna().all()
    )
    unresolved_start = start + config.preprocess.ffill_limit
    assert processed.loc[unresolved_start : unresolved_start + 1, "temp_clean"].isna().all()
    assert processed.loc[unresolved_start : unresolved_start + 1, "unscorable"].all()


def test_pre_05_features_are_causal_and_warmup_is_unscorable(tmp_path: Path) -> None:
    """T-PRE-05: future changes leave prior features unchanged and warmup is masked."""
    config = load_config("config.yaml")
    frame = generate_sensor_data(config, tmp_path / "data.csv")
    changed = frame.copy()
    cutoff = config.data.baseline_rows + 20
    changed.loc[cutoff + 1 :, "temp"] = changed.loc[cutoff + 1 :, "temp"] + 100.0
    first, _ = preprocess_sensor_data(frame, config)
    second, _ = preprocess_sensor_data(changed, config)
    features = [
        f"{prefix}_{sensor}" for prefix in ("z", "rstd", "delta", "rstd_raw") for sensor in SENSORS
    ]
    np.testing.assert_allclose(first.loc[:cutoff, features], second.loc[:cutoff, features])
    warmup = max(config.preprocess.rolling_window - 1, 1)
    assert first.loc[: warmup - 1, "unscorable"].all()
