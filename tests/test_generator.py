"""Tests for reproducible sensor data generation."""

from pathlib import Path

import pandas as pd
import pytest

from factory_agent.config import Config, FaultName, load_config
from factory_agent.generator import FAULT_NAMES, SENSORS, generate_sensor_data


def _fault_runs(frame: pd.DataFrame, fault: FaultName) -> list[list[int]]:
    """Return contiguous ground-truth row runs for one fault type."""
    active = frame.index[frame["fault_type"].eq(fault)].to_list()
    runs: list[list[int]] = []
    for row in active:
        if not runs or row > runs[-1][-1] + 1:
            runs.append([row])
        else:
            runs[-1].append(row)
    return runs


def test_gen_01_normal_rows_respect_configured_ranges(tmp_path: Path) -> None:
    """T-GEN-01: baseline readings stay inside normal ranges."""
    config = load_config("config.yaml")
    frame = generate_sensor_data(config, tmp_path / "data.csv")
    normal = frame.iloc[: config.data.baseline_rows].loc[:, SENSORS]
    for sensor in SENSORS:
        low, high = config.normal_range[sensor]
        assert normal[sensor].dropna().between(low, high).all()


def test_gen_02_fault_event_counts_match_configuration(tmp_path: Path) -> None:
    """T-GEN-02: each fault has exactly the configured number of event runs."""
    config = load_config("config.yaml")
    frame = generate_sensor_data(config, tmp_path / "data.csv")
    for fault, expected in config.faults.items():
        assert len(_fault_runs(frame, fault)) == expected


def test_gen_03_seed_reproduces_data(tmp_path: Path) -> None:
    """T-GEN-03: identical seeds reproduce data and different seeds change it."""
    config = load_config("config.yaml")
    first = generate_sensor_data(config, tmp_path / "first.csv")
    second = generate_sensor_data(config, tmp_path / "second.csv")
    pd.testing.assert_frame_equal(first, second)
    other_config = config.model_copy(update={"seed": config.seed + 1})
    assert not first.equals(generate_sensor_data(other_config, tmp_path / "third.csv"))


def test_gen_04_baseline_has_no_injections(tmp_path: Path) -> None:
    """T-GEN-04: baseline rows have no faults, missing values, or error codes."""
    config = load_config("config.yaml")
    frame = generate_sensor_data(config, tmp_path / "data.csv").iloc[: config.data.baseline_rows]
    assert frame["label"].eq("normal").all()
    assert frame["fault_type"].eq("normal").all()
    assert not frame.loc[:, SENSORS].isna().any().any()
    assert not frame.loc[:, SENSORS].eq(config.data.error_code).any().any()


def test_gen_05_timestamps_are_regular(tmp_path: Path) -> None:
    """T-GEN-05: generated timestamps increase at the configured interval."""
    config = load_config("config.yaml")
    frame = generate_sensor_data(config, tmp_path / "data.csv")
    timestamps = pd.to_datetime(frame["timestamp"])
    assert timestamps.is_monotonic_increasing and timestamps.is_unique
    assert timestamps.diff().dropna().eq(pd.Timedelta(minutes=config.data.interval_minutes)).all()


def test_gen_06_event_spacing_uses_configured_gap(tmp_path: Path) -> None:
    """T-GEN-06: all fault runs are separated by min_event_gap clean rows."""
    config = load_config("config.yaml")
    frame = generate_sensor_data(config, tmp_path / "data.csv")
    active = sorted(
        row for fault in FAULT_NAMES for run in _fault_runs(frame, fault) for row in run
    )
    event_runs: list[list[int]] = []
    for row in active:
        if not event_runs or row > event_runs[-1][-1] + 1:
            event_runs.append([row])
        else:
            event_runs[-1].append(row)
    assert len(event_runs) == sum(config.faults.values())
    assert all(
        right[0] - left[-1] - 1 >= config.data.min_event_gap
        for left, right in zip(event_runs, event_runs[1:], strict=False)
    )


def test_gen_07_sensor_stuck_segment_is_flat(tmp_path: Path) -> None:
    """T-GEN-07: non-missing sensor_stuck values are constant."""
    config = load_config("config.yaml")
    frame = generate_sensor_data(config, tmp_path / "data.csv")
    for run in _fault_runs(frame, "sensor_stuck"):
        stuck = frame.loc[run, SENSORS].replace(config.data.error_code, float("nan"))
        assert (stuck.std(ddof=0).dropna() == 0).all()


def test_gen_08_threshold_blind_faults_never_breach(tmp_path: Path) -> None:
    """T-GEN-08: each threshold-blind row remains within all hard limits."""
    from factory_agent.config import load_config

    config = load_config("config.yaml")
    frame = generate_sensor_data(config, tmp_path / "data.csv")
    blind_types = config.fault_groups["threshold_blind"]
    blind = frame.loc[frame["fault_type"].isin(blind_types)].replace(
        config.data.error_code, float("nan")
    )
    threshold = config.abnormal_threshold
    assert (
        blind["temp"]
        .dropna()
        .between(threshold["temp_low"], threshold["temp_high"], inclusive="neither")
        .all()
    )
    assert (
        blind["pressure"]
        .dropna()
        .between(threshold["pressure_low"], threshold["pressure_high"], inclusive="neither")
        .all()
    )
    assert blind["vibration"].dropna().lt(threshold["vibration_high"]).all()


def test_gen_09_variance_burst_stays_normal_and_increases_rolling_std(tmp_path: Path) -> None:
    """T-GEN-09: variance bursts stay in range and have elevated rolling variance."""
    config = load_config("config.yaml")
    frame = generate_sensor_data(config, tmp_path / "data.csv")
    for run in _fault_runs(frame, "variance_burst"):
        burst = frame.loc[run, SENSORS].replace(config.data.error_code, float("nan"))
        for sensor in SENSORS:
            lower, upper = config.normal_range[sensor]
            assert burst[sensor].dropna().between(lower, upper).all()
            baseline_std = (
                frame.iloc[: config.data.baseline_rows][sensor]
                .rolling(config.preprocess.rolling_window)
                .std()
                .mean()
            )
            burst_std = burst[sensor].rolling(config.preprocess.rolling_window).std().mean()
            assert burst_std >= 2 * baseline_std


def test_gen_10_visible_faults_breach_and_impossible_layout_fails(tmp_path: Path) -> None:
    """T-GEN-10: visible events breach and impossible event layouts raise."""
    config = load_config("config.yaml")
    frame = generate_sensor_data(config, tmp_path / "data.csv")
    threshold = config.abnormal_threshold
    for fault in config.fault_groups["threshold_visible"]:
        for run in _fault_runs(frame, fault):
            event = frame.loc[run]
            breached = (
                event["temp"].gt(threshold["temp_high"])
                | event["temp"].lt(threshold["temp_low"])
                | event["pressure"].gt(threshold["pressure_high"])
                | event["pressure"].lt(threshold["pressure_low"])
                | event["vibration"].gt(threshold["vibration_high"])
            )
            assert breached.any()
    raw = config.model_dump()
    raw["data"]["n_rows"] = 200
    raw["data"]["baseline_rows"] = 190
    tiny_config = Config.model_validate(raw)
    with pytest.raises(ValueError, match="cannot place"):
        generate_sensor_data(tiny_config, tmp_path / "tiny.csv")
