"""Tests for the interactive fault injection test station."""

import json
import sys
import threading
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import numpy as np
import pytest

from factory_agent.config import Config, load_config
from factory_agent.demo_server import (
    DemoRequestHandler,
    _finite_value,
    build_fault_stream,
    create_demo_session,
    fault_input_options,
    main,
    serve,
)


@pytest.fixture
def config() -> Config:
    """Load the repository test configuration."""
    return load_config("config.yaml")


def _default_inputs(config: Config, fault: str) -> dict[str, object]:
    """Build browser-equivalent inputs from configured defaults."""
    definition = next(item for item in fault_input_options(config)["faults"] if item["id"] == fault)
    return {field["key"]: field["value"] for field in definition["inputs"]}


def test_demo_01_options_expose_all_configured_fault_controls(config: Config) -> None:
    """T-DEMO-01: controls and bounds are based on config and cover each fault pattern."""
    options = fault_input_options(config)
    assert {fault["id"] for fault in options["faults"]} == {
        "overheat",
        "pressure_spike",
        "bearing_wear",
        "sensor_stuck",
        "multi_drift",
        "variance_burst",
    }
    pressure = next(item for item in options["faults"] if item["id"] == "pressure_spike")
    assert pressure["inputs"][0]["value"] == config.demo.pressure_spike_pressure
    assert pressure["inputs"][0]["min"] == config.abnormal_threshold["pressure_high"]


def test_demo_01_builds_causal_fault_signals_without_ground_truth_changes(
    config: Config,
) -> None:
    """T-DEMO-01: user-selected mode prepares sensor values but leaves labels neutral."""
    faults = (
        "overheat",
        "pressure_spike",
        "bearing_wear",
        "sensor_stuck",
        "multi_drift",
        "variance_burst",
    )
    for fault in faults:
        stream = build_fault_stream(config, Path.cwd(), fault, _default_inputs(config, fault))
        injected = stream.iloc[config.data.baseline_rows : -config.demo.recovery_rows]
        assert len(injected) > 0
        assert stream["label"].eq("normal").all()
        assert stream["fault_type"].eq("normal").all()
    pressure = build_fault_stream(
        config, Path.cwd(), "pressure_spike", {"pressure_value": 1.1}
    )
    assert pressure.iloc[config.data.baseline_rows]["pressure"] == 1.1


def test_demo_01_rejects_out_of_range_inputs(config: Config) -> None:
    """T-DEMO-01: user values cannot exceed config-derived sensor bounds."""
    inputs = _default_inputs(config, "pressure_spike")
    inputs["pressure_value"] = config.demo.pressure_spike_pressure * 100
    with pytest.raises(ValueError, match="between"):
        build_fault_stream(config, Path.cwd(), "pressure_spike", inputs)
    with pytest.raises(ValueError, match="unsupported fault mode"):
        build_fault_stream(config, Path.cwd(), "unknown", {})
    stuck = {"sensor": "temp", "stuck_value": 48.0}
    stuck_stream = build_fault_stream(config, Path.cwd(), "sensor_stuck", stuck)
    assert stuck_stream.iloc[config.data.baseline_rows]["temp"] == 48.0


@pytest.mark.parametrize(
    ("fault", "expected_type"),
    [
        ("overheat", "BREACH"),
        ("pressure_spike", "BREACH"),
        ("bearing_wear", "BREACH"),
        ("sensor_stuck", None),
        ("multi_drift", "PATTERN"),
        ("variance_burst", "PATTERN"),
    ],
)
def test_demo_01_fault_signals_are_scored_without_forcing_alerts(
    config: Config, fault: str, expected_type: str | None
) -> None:
    """T-DEMO-01: all six seeded signals use real thresholds and Isolation Forest scoring."""
    session = create_demo_session(config, Path.cwd(), fault, _default_inputs(config, fault))
    results = []
    while session.position < session.total:
        results.append(session.step())
    observed = next((row["alert_type"] for row in results if row["is_alert"]), None)
    assert observed == expected_type
    if expected_type is None:
        assert all(row["advice"] is None for row in results)
    else:
        alert = next(row for row in results if row["is_alert"])
        assert alert["advice"]["alert_type"] == expected_type
        assert alert["incident"]["alert_type"] == expected_type


def test_demo_01_online_session_returns_real_breach_and_sop_advice(config: Config) -> None:
    """T-DEMO-01: online scoring opens a BREACH incident and retrieves its approved SOP."""
    session = create_demo_session(
        config, Path.cwd(), "pressure_spike", _default_inputs(config, "pressure_spike")
    )
    assert session.total > config.demo.recovery_rows
    results = []
    while True:
        result = session.step()
        if result.get("done") and "timestamp" not in result:
            break
        results.append(result)
        if result["done"]:
            break
    breach = next(result for result in results if result["alert_type"] == "BREACH")
    assert breach["incident"]["alert_type"] == "BREACH"
    assert breach["advice"]["alert_type"] == "BREACH"
    assert breach["advice"]["sop_refs"] == ["SOP-PRESS-01"]
    assert breach["ticket_eligible"] is True
    assert _finite_value(np.nan) is None
    assert _finite_value(1.25) == 1.25


def test_demo_01_http_api_serves_controls_and_steps_a_session(config: Config) -> None:
    """T-DEMO-01: local JSON endpoints return serializable scores and advice."""
    handler = partial(DemoRequestHandler, config=config, root=Path.cwd())
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    origin = f"http://127.0.0.1:{server.server_port}"
    try:
        with urlopen(f"{origin}/api/options", timeout=5) as response:
            options = json.loads(response.read())
        assert len(options["faults"]) == 6
        body = json.dumps(
            {
                "fault": "pressure_spike",
                "inputs": _default_inputs(config, "pressure_spike"),
            }
        ).encode()
        request = Request(
            f"{origin}/api/session",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(request, timeout=20) as response:
            session_id = json.loads(response.read())["session_id"]
        step_request = Request(
            f"{origin}/api/session/{session_id}/step",
            data=b"{}",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(step_request, timeout=10) as response:
            first = json.loads(response.read())
        assert first["alert_type"] == "BREACH"
        assert first["advice"]["sop_refs"] == ["SOP-PRESS-01"]
        invalid = Request(
            f"{origin}/api/session",
            data=b'{"fault":"pressure_spike","inputs":{"pressure_value":999}}',
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(HTTPError) as error:
            urlopen(invalid, timeout=5)
        assert error.value.code == 400
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_demo_01_server_entrypoints_use_loopback_and_cli_arguments(
    config: Config, monkeypatch: pytest.MonkeyPatch
) -> None:
    """T-DEMO-01: server binds loopback and module CLI passes its config and port."""
    captured: dict[str, object] = {}

    class FakeServer:
        def __init__(self, address: tuple[str, int], handler: object) -> None:
            captured["address"] = address
            captured["handler"] = handler

        def serve_forever(self) -> None:
            captured["served"] = True

        def server_close(self) -> None:
            captured["closed"] = True

    monkeypatch.setattr("factory_agent.demo_server.ThreadingHTTPServer", FakeServer)
    serve("config.yaml", 8123)
    assert captured["address"] == ("127.0.0.1", 8123)
    assert captured["served"] and captured["closed"]
    invoked: list[tuple[str, int]] = []
    monkeypatch.setattr(
        "factory_agent.demo_server.serve",
        lambda path, port: invoked.append((path, port)),
    )
    monkeypatch.setattr(
        sys, "argv", ["factory-alert-demo", "--config", "config.yaml", "--port", "8124"]
    )
    assert main() == 0
    assert invoked == [("config.yaml", 8124)]
