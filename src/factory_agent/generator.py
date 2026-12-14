"""Seeded generation of synthetic factory sensor data."""

from pathlib import Path

import numpy as np
import pandas as pd

from factory_agent.config import Config, FaultName, SensorName

SENSORS: tuple[SensorName, ...] = ("temp", "pressure", "vibration")
FAULT_NAMES: tuple[FaultName, ...] = (
    "overheat",
    "pressure_spike",
    "bearing_wear",
    "sensor_stuck",
    "multi_drift",
    "variance_burst",
)
EVENT_LENGTHS: dict[FaultName, tuple[int, int]] = {
    "overheat": (12, 18),
    "pressure_spike": (3, 5),
    "bearing_wear": (15, 15),
    "sensor_stuck": (8, 8),
    "multi_drift": (10, 10),
    "variance_burst": (10, 12),
}


def _event_layout(config: Config, rng: np.random.Generator) -> list[tuple[FaultName, int, int]]:
    """Place every configured event after baseline with the configured gap."""
    requested: list[tuple[FaultName, int]] = []
    for fault in FAULT_NAMES:
        low, high = EVENT_LENGTHS[fault]
        for _ in range(config.faults[fault]):
            requested.append((fault, int(rng.integers(low, high + 1))))
    requested = [requested[index] for index in rng.permutation(len(requested))]
    required_rows = sum(length for _, length in requested) + config.data.min_event_gap * max(
        len(requested) - 1, 0
    )
    available_rows = config.data.n_rows - config.data.baseline_rows
    if required_rows > available_rows:
        raise ValueError(
            f"cannot place {len(requested)} events after baseline: need {required_rows} rows, "
            f"have {available_rows}"
        )
    spare_rows = available_rows - required_rows
    extra_gaps = rng.multinomial(spare_rows, np.full(len(requested) + 1, 1 / (len(requested) + 1)))
    cursor = config.data.baseline_rows + int(extra_gaps[0])
    events: list[tuple[FaultName, int, int]] = []
    for index, (fault, length) in enumerate(requested):
        events.append((fault, cursor, length))
        cursor += length
        if index < len(requested) - 1:
            cursor += config.data.min_event_gap + int(extra_gaps[index + 1])
    return events


def _normal_values(config: Config, rng: np.random.Generator) -> np.ndarray:
    """Generate clipped, weakly correlated normal sensor values with slow drift."""
    means = np.array([47.5, 1.025, 0.030])
    scales = np.array([0.9, 0.008, 0.004])
    correlation = np.array([[1.0, 0.3, 0.0], [0.3, 1.0, 0.0], [0.0, 0.0, 1.0]])
    values = rng.multivariate_normal(
        means, np.outer(scales, scales) * correlation, size=config.data.n_rows
    )
    phase = np.linspace(0.0, 2.0 * np.pi, config.data.n_rows)
    amplitudes = np.array([0.5, 0.005, 0.002])
    values += np.sin(phase)[:, None] * amplitudes
    for index, sensor in enumerate(SENSORS):
        lower, upper = config.normal_range[sensor]
        values[:, index] = np.clip(values[:, index], lower, upper)
    return values


def _inject_event(
    values: np.ndarray,
    labels: np.ndarray,
    fault_types: np.ndarray,
    fault: FaultName,
    start: int,
    length: int,
    rng: np.random.Generator,
    config: Config,
) -> None:
    """Inject one spec-defined fault and apply its ground-truth row labels."""
    stop = start + length
    progress = np.linspace(0.0, 1.0, length)
    if fault == "overheat":
        values[start:stop, 0] = np.linspace(48.0, rng.uniform(53.0, 57.0), length)
        values[start:stop, 2] += rng.uniform(0.005, 0.01)
        abnormal = progress >= 0.35
    elif fault == "pressure_spike":
        values[start:stop, 1] = rng.uniform(1.09, 1.15)
        abnormal = np.ones(length, dtype=bool)
    elif fault == "bearing_wear":
        values[start:stop, 2] = np.linspace(0.04, rng.uniform(0.08, 0.11), length)
        abnormal = progress >= 0.35
    elif fault == "sensor_stuck":
        values[start:stop] = values[start]
        abnormal = np.ones(length, dtype=bool)
    elif fault == "multi_drift":
        values[start:stop, 0] = rng.uniform(50.5, 51.5)
        values[start:stop, 1] = rng.uniform(1.055, 1.075)
        values[start:stop, 2] = rng.uniform(0.05, 0.065)
        abnormal = np.ones(length, dtype=bool)
    else:
        for sensor_index, sensor in enumerate(SENSORS):
            lower, upper = config.normal_range[sensor]
            low_value = lower + (upper - lower) * 0.1
            high_value = upper - (upper - lower) * 0.1
            values[start:stop, sensor_index] = np.where(
                np.arange(length) % 2 == 0, low_value, high_value
            )
        abnormal = np.ones(length, dtype=bool)
    labels[start:stop][abnormal] = "abnormal"
    fault_types[start:stop][abnormal] = fault


def generate_sensor_data(config: Config, output_path: str | Path | None = None) -> pd.DataFrame:
    """Generate reproducible sensor readings and write the configured CSV."""
    rng = np.random.default_rng(config.seed)
    values = _normal_values(config, rng)
    labels = np.full(config.data.n_rows, "normal", dtype=object)
    fault_types = labels.copy()
    for fault, start, length in _event_layout(config, rng):
        _inject_event(values, labels, fault_types, fault, start, length, rng, config)

    timestamps = pd.date_range(
        config.data.start, periods=config.data.n_rows, freq=f"{config.data.interval_minutes}min"
    )
    frame = pd.DataFrame(values, columns=SENSORS)
    frame.insert(0, "timestamp", timestamps)
    frame["label"] = labels
    frame["fault_type"] = fault_types

    eligible = np.arange(config.data.baseline_rows, config.data.n_rows)
    cells = len(eligible) * len(SENSORS)
    positions = rng.permutation(cells)
    missing_count = int(round(cells * config.data.missing_rate))
    error_count = int(round(cells * config.data.error_code_rate))
    for position in positions[:missing_count]:
        row, column = eligible[position // len(SENSORS)], SENSORS[position % len(SENSORS)]
        frame.loc[row, column] = np.nan
    for position in positions[missing_count : missing_count + error_count]:
        row, column = eligible[position // len(SENSORS)], SENSORS[position % len(SENSORS)]
        frame.loc[row, column] = config.data.error_code

    target = Path(output_path or config.data.csv_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(target, index=False)
    return frame
