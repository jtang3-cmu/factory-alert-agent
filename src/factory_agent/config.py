"""Configuration loading and validation."""

from pathlib import Path
from typing import Annotated, Literal, cast, get_args

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

FaultName = Literal[
    "overheat",
    "pressure_spike",
    "bearing_wear",
    "sensor_stuck",
    "multi_drift",
    "variance_burst",
]
SensorName = Literal["temp", "pressure", "vibration"]
PositiveInt = Annotated[int, Field(gt=0)]
NonNegativeInt = Annotated[int, Field(ge=0)]
Rate = Annotated[float, Field(ge=0, lt=1)]


class StrictModel(BaseModel):
    """Base configuration model that rejects unknown keys."""

    model_config = ConfigDict(extra="forbid")


class DataConfig(StrictModel):
    """Sensor data generation configuration."""

    n_rows: Annotated[int, Field(ge=100, le=500)]
    interval_minutes: PositiveInt
    start: str
    baseline_rows: PositiveInt
    min_event_gap: NonNegativeInt
    missing_rate: Rate
    error_code_rate: Rate
    error_code: float
    csv_path: str


class PreprocessConfig(StrictModel):
    """Causal feature and imputation configuration."""

    rolling_window: PositiveInt
    ffill_limit: NonNegativeInt


class DetectorConfig(StrictModel):
    """Detection configuration needed by later pipeline stages."""

    n_estimators: PositiveInt
    fusion: Literal["max", "weighted"]
    weighted: dict[Literal["rule", "iforest"], float]
    hard_breach_floor: Annotated[float, Field(ge=0, le=1)]
    flatline_eps: Annotated[float, Field(gt=0)]
    burst_rstd_z: float
    affected_share: Annotated[float, Field(ge=0, le=1)]
    alert_threshold: Annotated[float, Field(ge=0, le=1)]
    pattern_escalate_rows: NonNegativeInt
    incident_gap: NonNegativeInt
    trend_window: PositiveInt


class AgentConfig(StrictModel):
    """Agent and advice configuration."""

    use_ollama: bool
    ollama_url: str
    ollama_model: str
    ollama_timeout_s: PositiveInt
    ollama_max_retries: NonNegativeInt
    ticket_alert_types: list[Literal["BREACH", "PATTERN"]]
    async_advice: bool
    recent_readings: PositiveInt
    stats_window: PositiveInt
    confidence_known_base: Annotated[float, Field(ge=0, le=1)]
    confidence_unknown_base: Annotated[float, Field(ge=0, le=1)]
    confidence_per_row: Annotated[float, Field(ge=0, le=1)]
    prompt_path: str
    prompt_versions: dict[str, str]
    prompt_eval_events: PositiveInt


class EvalConfig(StrictModel):
    """Evaluation configuration."""

    event_tolerance_rows: NonNegativeInt
    robustness_seed_start: NonNegativeInt
    robustness_seed_count: PositiveInt
    max_false_incidents_per_100: Annotated[float, Field(ge=0)]


class DemoConfig(StrictModel):
    """Default signal controls and replay settings for the local test station."""

    server_port: PositiveInt
    max_request_bytes: PositiveInt
    recovery_rows: PositiveInt
    step_delay_ms: PositiveInt
    overheat_peak_temp: float
    pressure_spike_pressure: float
    bearing_wear_peak_vibration: float
    sensor_stuck_sensor: SensorName
    sensor_stuck_value: float
    multi_drift_temp: float
    multi_drift_pressure: float
    multi_drift_vibration: float
    variance_fraction: Annotated[float, Field(gt=0, lt=0.5)]
    variance_fraction_min: Annotated[float, Field(gt=0)]
    variance_fraction_max: Annotated[float, Field(gt=0, le=0.5)]
    input_margin_factor: Annotated[float, Field(gt=0)]


class PathsConfig(StrictModel):
    """Project output paths."""

    outputs: str
    figures: str
    sop: str
    ai_log: str


class Config(StrictModel):
    """Validated project configuration."""

    seed: NonNegativeInt
    data: DataConfig
    normal_range: dict[SensorName, tuple[float, float]]
    abnormal_threshold: dict[str, float]
    faults: dict[FaultName, NonNegativeInt]
    fault_groups: dict[Literal["threshold_visible", "threshold_blind"], list[FaultName]]
    preprocess: PreprocessConfig
    detector: DetectorConfig
    agent: AgentConfig
    eval: EvalConfig
    paths: PathsConfig
    demo: DemoConfig

    @model_validator(mode="after")
    def validate_configuration(self) -> "Config":
        """Validate cross-field constraints and configured sensor groups."""
        if self.data.baseline_rows >= self.data.n_rows:
            raise ValueError("data.baseline_rows must be less than data.n_rows")
        if self.data.missing_rate + self.data.error_code_rate >= 1:
            raise ValueError("missing_rate + error_code_rate must be less than 1")
        if set(self.normal_range) != {"temp", "pressure", "vibration"}:
            raise ValueError("normal_range must define temp, pressure, and vibration")
        for name, bounds in self.normal_range.items():
            if bounds[0] >= bounds[1]:
                raise ValueError(f"normal_range.{name} must have lower < upper")
        if set(self.faults) != set(get_args(FaultName)):
            raise ValueError("faults must define all six supported fault types")
        visible = set(self.fault_groups["threshold_visible"])
        blind = set(self.fault_groups["threshold_blind"])
        expected_visible = {"overheat", "pressure_spike", "bearing_wear"}
        expected_blind = {"sensor_stuck", "multi_drift", "variance_burst"}
        if visible != expected_visible or blind != expected_blind:
            raise ValueError("fault_groups do not match the spec-defined visible and blind groups")
        if self.demo.overheat_peak_temp <= self.abnormal_threshold["temp_high"]:
            raise ValueError("demo.overheat_peak_temp must exceed the configured high threshold")
        if self.demo.pressure_spike_pressure <= self.abnormal_threshold["pressure_high"]:
            raise ValueError(
                "demo.pressure_spike_pressure must exceed the configured high threshold"
            )
        if (
            self.demo.bearing_wear_peak_vibration
            <= self.abnormal_threshold["vibration_high"]
        ):
            raise ValueError(
                "demo.bearing_wear_peak_vibration must exceed the configured threshold"
            )
        if not (
            self.demo.variance_fraction_min
            < self.demo.variance_fraction
            < self.demo.variance_fraction_max
        ):
            raise ValueError("demo.variance_fraction must be between its configured limits")
        drift_values = {
            "temp": self.demo.multi_drift_temp,
            "pressure": self.demo.multi_drift_pressure,
            "vibration": self.demo.multi_drift_vibration,
        }
        for sensor, value in drift_values.items():
            selected_sensor = cast(SensorName, sensor)
            if not (
                self.normal_range[selected_sensor][1]
                < value
                < self.abnormal_threshold[f"{sensor}_high"]
            ):
                raise ValueError(
                    f"demo.multi_drift_{sensor} must be normal-range high but below threshold"
                )
        if not (
            self.normal_range[self.demo.sensor_stuck_sensor][0]
            <= self.demo.sensor_stuck_value
            <= self.normal_range[self.demo.sensor_stuck_sensor][1]
        ):
            raise ValueError("demo.sensor_stuck_value must be inside its sensor's normal range")
        return self


def load_config(path: str | Path) -> Config:
    """Load and validate a YAML configuration file."""
    config_path = Path(path)
    with config_path.open(encoding="utf-8") as stream:
        raw = yaml.safe_load(stream)
    if not isinstance(raw, dict):
        raise ValueError("configuration root must be a mapping")
    return Config.model_validate(raw)
