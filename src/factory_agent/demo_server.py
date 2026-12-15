"""Local HTTP server for interactive, real-time fault injection demos."""

import argparse
import json
import math
import threading
import uuid
from dataclasses import dataclass
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, cast
from urllib.parse import urlparse

import numpy as np
import pandas as pd

from factory_agent.advisor import TemplateAdvisor
from factory_agent.config import Config, FaultName, SensorName, load_config
from factory_agent.detector import FEATURE_COLUMNS, fit_iforest
from factory_agent.generator import EVENT_LENGTHS, FAULT_NAMES, SENSORS, _normal_values
from factory_agent.online import OnlineDetector
from factory_agent.preprocess import preprocess_sensor_data
from factory_agent.tools import FactoryTools

ROOT = Path(__file__).resolve().parents[2]
FAULT_LABELS: dict[FaultName, str] = {
    "overheat": "過熱",
    "pressure_spike": "壓力突波",
    "bearing_wear": "軸承磨損",
    "sensor_stuck": "感測器卡值",
    "multi_drift": "多感測器漂移",
    "variance_burst": "變異突增",
}
SENSOR_LABELS: dict[SensorName, str] = {
    "temp": "溫度",
    "pressure": "壓力",
    "vibration": "振動",
}


def fault_input_options(config: Config) -> dict[str, Any]:
    """Build browser controls and their bounds from validated configuration."""
    drift = {
        "temp": config.demo.multi_drift_temp,
        "pressure": config.demo.multi_drift_pressure,
        "vibration": config.demo.multi_drift_vibration,
    }
    return {
        "faults": [
            {
                "id": name,
                "label": FAULT_LABELS[name],
                "inputs": _fault_fields(config, name, drift),
            }
            for name in FAULT_NAMES
        ],
        "sensor_labels": SENSOR_LABELS,
        "thresholds": config.abnormal_threshold,
        "normal_range": config.normal_range,
        "recovery_rows": config.demo.recovery_rows,
        "step_delay_ms": config.demo.step_delay_ms,
    }


def _fault_fields(
    config: Config,
    fault: FaultName,
    drift: dict[str, float],
) -> list[dict[str, Any]]:
    """Describe editable signal inputs for one supported fault pattern."""
    demo = config.demo
    ranges = config.normal_range
    thresholds = config.abnormal_threshold
    if fault == "overheat":
        return [
            _number_field(
                "temp_peak",
                "故障期間溫度目標",
                demo.overheat_peak_temp,
                thresholds["temp_high"],
                thresholds["temp_high"]
                + (thresholds["temp_high"] - ranges["temp"][1]) * demo.input_margin_factor,
                "°C",
            )
        ]
    if fault == "pressure_spike":
        return [
            _number_field(
                "pressure_value",
                "壓力輸入值",
                demo.pressure_spike_pressure,
                thresholds["pressure_high"],
                thresholds["pressure_high"]
                + (thresholds["pressure_high"] - ranges["pressure"][1])
                * demo.input_margin_factor,
                "MPa",
            )
        ]
    if fault == "bearing_wear":
        return [
            _number_field(
                "vibration_peak",
                "故障期間振動目標",
                demo.bearing_wear_peak_vibration,
                thresholds["vibration_high"],
                thresholds["vibration_high"]
                + (thresholds["vibration_high"] - ranges["vibration"][1])
                * demo.input_margin_factor,
                "mm/s",
            )
        ]
    if fault == "sensor_stuck":
        return [
            {
                "key": "sensor",
                "label": "卡值感測器",
                "type": "select",
                "value": demo.sensor_stuck_sensor,
                "options": [
                    {"value": sensor, "label": SENSOR_LABELS[sensor]} for sensor in SENSORS
                ],
            },
            _number_field(
                "stuck_value",
                "固定讀值",
                demo.sensor_stuck_value,
                ranges[demo.sensor_stuck_sensor][0],
                ranges[demo.sensor_stuck_sensor][1],
                "",
            ),
        ]
    if fault == "multi_drift":
        return [
            _number_field(
                f"{sensor}_value",
                f"{SENSOR_LABELS[sensor]}漂移值",
                drift[sensor],
                ranges[sensor][1],
                thresholds[f"{sensor}_high"],
                {"temp": "°C", "pressure": "MPa", "vibration": "mm/s"}[sensor],
            )
            for sensor in SENSORS
        ]
    return [
        _number_field(
            "fraction",
            "正常範圍內波動比例",
            demo.variance_fraction,
            demo.variance_fraction_min,
            demo.variance_fraction_max,
            "",
        )
    ]


def _number_field(
    key: str, label: str, value: float, minimum: float, maximum: float, unit: str
) -> dict[str, Any]:
    """Return one numeric control definition."""
    return {
        "key": key,
        "label": label,
        "type": "number",
        "value": value,
        "min": minimum,
        "max": maximum,
        "step": "any",
        "unit": unit,
    }


def build_fault_stream(
    config: Config,
    root: Path,
    fault: str,
    inputs: dict[str, Any],
) -> pd.DataFrame:
    """Prepare one configured baseline plus a user-edited fault signal and recovery."""
    if fault not in FAULT_NAMES:
        raise ValueError(f"unsupported fault mode: {fault}")
    selected = cast(FaultName, fault)
    input_defs = _fault_fields(
        config,
        selected,
        {
            "temp": config.demo.multi_drift_temp,
            "pressure": config.demo.multi_drift_pressure,
            "vibration": config.demo.multi_drift_vibration,
        },
    )
    allowed = {field["key"] for field in input_defs}
    if set(inputs) != allowed:
        raise ValueError(f"inputs for {fault} must be exactly: {sorted(allowed)}")
    _validate_fault_inputs(config, selected, inputs, input_defs)

    data_path = Path(config.data.csv_path)
    if not data_path.is_absolute():
        data_path = root / data_path
    if not data_path.is_file():
        raise FileNotFoundError(f"sensor baseline is missing: {data_path}; run make data first")
    baseline = pd.read_csv(data_path).loc[: config.data.baseline_rows - 1, ["timestamp", *SENSORS]]
    if len(baseline) != config.data.baseline_rows:
        raise ValueError("sensor data does not contain the configured baseline rows")

    rng = np.random.default_rng(config.seed)
    low, high = EVENT_LENGTHS[selected]
    fault_rows = int(rng.integers(low, high + 1))
    recovery_rows = config.demo.recovery_rows
    generated = _normal_values(config, rng)
    if fault_rows + recovery_rows > len(generated):
        raise ValueError("configured demo signal exceeds the configured generated row capacity")
    readings = generated[: fault_rows + recovery_rows].copy()
    event = readings[:fault_rows]
    if selected == "overheat":
        start = float(baseline.iloc[-1]["temp"])
        event[:, 0] = np.linspace(start, float(inputs["temp_peak"]), fault_rows)
    elif selected == "pressure_spike":
        event[:, 1] = float(inputs["pressure_value"])
    elif selected == "bearing_wear":
        start = float(baseline.iloc[-1]["vibration"])
        event[:, 2] = np.linspace(start, float(inputs["vibration_peak"]), fault_rows)
    elif selected == "sensor_stuck":
        sensor = cast(SensorName, inputs["sensor"])
        event[:, SENSORS.index(sensor)] = float(inputs["stuck_value"])
    elif selected == "multi_drift":
        for index, sensor in enumerate(SENSORS):
            event[:, index] = float(inputs[f"{sensor}_value"])
    else:
        fraction = float(inputs["fraction"])
        for index, sensor in enumerate(SENSORS):
            sensor_range = config.normal_range[sensor]
            low_value = sensor_range[0] + (sensor_range[1] - sensor_range[0]) * fraction
            high_value = sensor_range[1] - (sensor_range[1] - sensor_range[0]) * fraction
            event[:, index] = np.where(np.arange(fault_rows) % 2 == 0, low_value, high_value)

    timestamp_start = pd.Timestamp(baseline.iloc[-1]["timestamp"]) + pd.Timedelta(
        minutes=config.data.interval_minutes
    )
    timestamps = pd.date_range(
        timestamp_start,
        periods=fault_rows + recovery_rows,
        freq=f"{config.data.interval_minutes}min",
    )
    signals = pd.DataFrame(readings, columns=SENSORS)
    signals.insert(0, "timestamp", timestamps)
    combined = pd.concat([baseline, signals], ignore_index=True)
    # The preprocessing contract requires evaluation columns. They are placeholders only;
    # OnlineDetector strips both fields, and the selected fault is never sent to scoring.
    combined["label"] = "normal"
    combined["fault_type"] = "normal"
    return combined


def _validate_fault_inputs(
    config: Config,
    fault: FaultName,
    inputs: dict[str, Any],
    definitions: list[dict[str, Any]],
) -> None:
    """Reject non-finite values, unknown sensor choices, and out-of-bound inputs."""
    for definition in definitions:
        key = definition["key"]
        value = inputs[key]
        if definition["type"] == "select":
            if value not in {option["value"] for option in definition["options"]}:
                raise ValueError(f"invalid sensor choice for {key}")
            continue
        if (
            isinstance(value, bool)
            or not isinstance(value, int | float)
            or not math.isfinite(value)
        ):
            raise ValueError(f"{key} must be a finite number")
        if fault == "sensor_stuck" and key == "stuck_value":
            continue
        if value < definition["min"] or value > definition["max"]:
            raise ValueError(f"{key} must be between {definition['min']} and {definition['max']}")
    if fault == "sensor_stuck":
        sensor = cast(SensorName, inputs["sensor"])
        lower, upper = config.normal_range[sensor]
        if not lower <= inputs["stuck_value"] <= upper:
            raise ValueError(f"stuck_value must be within the configured {sensor} normal range")
    if fault == "multi_drift":
        for sensor in SENSORS:
            value = inputs[f"{sensor}_value"]
            if not (
                config.normal_range[sensor][1]
                <= value
                <= config.abnormal_threshold[f"{sensor}_high"]
            ):
                raise ValueError(f"{sensor}_value must stay within its configured input range")


@dataclass
class DemoSession:
    """Hold one isolated causal stream and its Agent advice state."""

    config: Config
    processed: pd.DataFrame
    online: OnlineDetector
    position: int = 0
    current_incident: dict[str, Any] | None = None
    current_advice: dict[str, Any] | None = None
    current_sops: list[dict[str, Any]] | None = None

    @property
    def total(self) -> int:
        """Return the number of injected and recovery samples."""
        return len(self.processed) - self.config.data.baseline_rows

    def step(self) -> dict[str, Any]:
        """Score the next sample and produce current SOP-backed advice if alerted."""
        if self.position >= self.total:
            return {"done": True, "position": self.position, "total": self.total}
        row_index = self.config.data.baseline_rows + self.position
        row = self.processed.iloc[row_index].to_dict()
        events = self.online.update({str(key): value for key, value in row.items()})
        score = events[0]
        incident: dict[str, Any] | None = None
        for event in events[1:]:
            incident_obj = event.get("incident")
            if incident_obj is None:
                continue
            incident = json.loads(json.dumps(incident_obj.to_dict(), default=str))
            self.current_incident = incident
            tools = FactoryTools(self.processed.iloc[: row_index + 1], self.config)
            keywords = [incident["fault_hint"]]
            if incident["dominant_sensor"]:
                keywords.append(incident["dominant_sensor"])
            self.current_sops = tools.search_sop(incident["fault_hint"], keywords)
            self.current_advice = TemplateAdvisor(self.config).advise(
                incident_obj, self.current_sops
            ).model_dump()
        readings = {
            sensor: _finite_value(row.get(f"{sensor}_clean", row.get(sensor)))
            for sensor in SENSORS
        }
        self.position += 1
        done = self.position >= self.total
        closed = []
        if done:
            closed = [
                json.loads(json.dumps(event["incident"].to_dict(), default=str))
                for event in self.online.close()
                if event["event"] == "incident_closed"
            ]
        return {
            "done": done,
            "position": self.position,
            "total": self.total,
            "timestamp": str(row["timestamp"]),
            "readings": readings,
            "scored": score["scored"],
            "fused_score": score["fused_score"],
            "is_alert": score["is_alert"],
            "alert_type": score["alert_type"],
            "incident": incident or self.current_incident,
            "advice": self.current_advice,
            "sops": self.current_sops or [],
            "closed_incidents": closed,
            "ticket_eligible": bool(
                (incident or self.current_incident or {}).get("alert_type")
                in self.config.agent.ticket_alert_types
                if incident or self.current_incident
                else False
            ),
        }


def _finite_value(value: Any) -> float | None:
    """Convert missing and non-finite readings to JSON null."""
    if value is None or pd.isna(value):
        return None
    numeric = float(value)
    return numeric if math.isfinite(numeric) else None


def create_demo_session(
    config: Config,
    root: Path,
    fault: str,
    inputs: dict[str, Any],
) -> DemoSession:
    """Fit on baseline rows, preprocess the injected stream causally, and create a session."""
    combined = build_fault_stream(config, root, fault, inputs)
    processed, _ = preprocess_sensor_data(combined, config)
    baseline = processed.loc[
        (processed.index < config.data.baseline_rows) & ~processed["unscorable"],
        list(FEATURE_COLUMNS),
    ]
    model = fit_iforest(baseline, config)
    online = OnlineDetector(model, config)
    return DemoSession(config=config, processed=processed, online=online)


class DemoRequestHandler(SimpleHTTPRequestHandler):
    """Serve the local demo files and a small JSON streaming API."""

    server_version = "FactoryAlertDemo/1.0"

    def __init__(self, *args: Any, config: Config, root: Path, **kwargs: Any) -> None:
        self.config = config
        self.root = root
        super().__init__(*args, directory=str(root), **kwargs)

    def do_GET(self) -> None:
        """Return options or a static demo asset."""
        if urlparse(self.path).path == "/api/options":
            self._json_response(200, fault_input_options(self.config))
            return
        if urlparse(self.path).path.startswith("/api/"):
            self._json_response(404, {"error": "API endpoint not found"})
            return
        super().do_GET()

    def do_POST(self) -> None:
        """Create an isolated run or score the next sample in an existing run."""
        try:
            body_length = int(self.headers.get("Content-Length", "0"))
            if body_length > self.config.demo.max_request_bytes:
                self._json_response(413, {"error": "request body is too large"})
                return
            payload = json.loads(self.rfile.read(body_length) or b"{}")
            if not isinstance(payload, dict):
                raise ValueError("request body must be a JSON object")
            path = urlparse(self.path).path
            if path == "/api/session":
                session = create_demo_session(
                    self.config,
                    self.root,
                    str(payload.get("fault", "")),
                    payload.get("inputs", {}),
                )
                session_id = uuid.uuid4().hex
                with _SESSION_LOCK:
                    _SESSIONS.clear()
                    _SESSIONS[session_id] = session
                self._json_response(
                    201,
                    {
                        "session_id": session_id,
                        "fault_label": FAULT_LABELS[cast(FaultName, payload["fault"])],
                        "total": session.total,
                    },
                )
                return
            if path.startswith("/api/session/") and path.endswith("/step"):
                session_id = path.split("/")[3]
                with _SESSION_LOCK:
                    active_session = _SESSIONS.get(session_id)
                    if active_session is None:
                        self._json_response(404, {"error": "session not found; start a new run"})
                        return
                    result = active_session.step()
                self._json_response(200, result)
                return
            self._json_response(404, {"error": "API endpoint not found"})
        except (KeyError, TypeError, ValueError, OSError) as error:
            self._json_response(400, {"error": str(error)})

    def _json_response(self, status: int, value: dict[str, Any]) -> None:
        """Write a UTF-8 JSON response with no-store caching."""
        payload = json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)


_SESSIONS: dict[str, DemoSession] = {}
_SESSION_LOCK = threading.Lock()


def serve(config_path: str = "config.yaml", port: int | None = None) -> None:
    """Start the test station on loopback using the supplied project config."""
    resolved_config = Path(config_path).resolve()
    config = load_config(resolved_config)
    root = resolved_config.parent
    selected_port = config.demo.server_port if port is None else port
    for key in ("csv_path",):
        value = Path(getattr(config.data, key))
        if not value.is_absolute():
            setattr(config.data, key, str(root / value))
    sop_path = Path(config.paths.sop)
    if not sop_path.is_absolute():
        config.paths.sop = str(root / sop_path)
    handler = partial(DemoRequestHandler, config=config, root=root)
    server = ThreadingHTTPServer(("127.0.0.1", selected_port), handler)
    print(f"Factory Alert test station: http://127.0.0.1:{selected_port}/demo/")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def main() -> int:
    """Run the local fault injection test station."""
    parser = argparse.ArgumentParser(prog="factory-alert-demo")
    parser.add_argument("--config", default="config.yaml")
    parser.add_argument("--port", type=int)
    arguments = parser.parse_args()
    serve(arguments.config, arguments.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
