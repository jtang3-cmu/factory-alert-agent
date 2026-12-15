"""D3 agent, tool, advisor, and output tests."""

import json
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from factory_agent.advisor import Advice, OllamaAdvisor, TemplateAdvisor
from factory_agent.agent import FactoryAgent, submit_async_advice
from factory_agent.tools import FactoryTools


def test_factory_tools_return_recent_stats_and_exact_sop(context) -> None:
    """Agent tools enforce trailing windows and exact fault-first SOP lookup."""
    config, data, _ = context
    tools = FactoryTools(data, config)
    end = str(data.loc[150, "timestamp"])
    recent = tools.get_recent_readings(end, config.agent.recent_readings)
    assert len(recent) == config.agent.recent_readings
    assert pd.Timestamp(recent[-1]["timestamp"]) <= pd.Timestamp(end)
    assert recent[-1]["temp"] == pytest.approx(data.loc[150, "temp_clean"])
    stats = tools.get_sensor_stats("temp", config.agent.stats_window, end)
    assert set(stats) == {"mean", "std", "max", "slope_per_min"}
    assert stats["mean"] is not None
    sops = tools.search_sop("variance_burst", ["wiring"])
    assert sops[0]["id"] == "SOP-VIB-02"
    assert len(sops) <= 2


def test_async_advice_submission_does_not_block_stream_caller(context) -> None:
    """T-AGT-07: delayed advice runs in the background and can be updated later."""
    config, _, incidents = context
    incident = incidents[0]
    tools = FactoryTools(pd.DataFrame(), config)
    sops = tools.search_sop(incident.fault_hint, [incident.fault_hint])
    started = threading.Event()
    release = threading.Event()

    class DelayedAdvisor(OllamaAdvisor):
        def advise(
            self,
            event: Any,
            entries: list[dict[str, Any]],
            context_data: dict[str, Any],
        ) -> tuple[Advice, bool]:
            started.set()
            release.wait()
            return self.template.advise(event, entries), False

    advisor = DelayedAdvisor(config, TemplateAdvisor(config))
    immediate = TemplateAdvisor(config).advise(incident, sops)
    with ThreadPoolExecutor(max_workers=1) as executor:
        future = submit_async_advice(executor, advisor, incident, sops, {})
        try:
            assert started.wait(config.agent.ollama_timeout_s)
            assert immediate.source == "template"
            assert not future.done()
        finally:
            release.set()
        final_advice, fallback = future.result()
    assert fallback is False
    assert final_advice.source == "template"


def test_agent_orders_incidents_traces_calls_and_tickets_only_selected_types(
    context, tmp_path: Path
) -> None:
    """T-AGT-01/06: deterministic order, complete trace, and configured ticket policy."""
    config, data, incidents = context
    config = config.model_copy(deep=True)
    config.paths.outputs = str(tmp_path)
    breach = next(item for item in incidents if item.alert_type == "BREACH")
    pattern = next(item for item in incidents if item.alert_type == "PATTERN")
    agent = FactoryAgent(data, [pattern, breach], config)
    alerts = agent.run()
    assert alerts[0]["incident"]["alert_type"] == "BREACH"
    assert sum(item["ticket_id"] is not None for item in alerts) == sum(
        item.alert_type in config.agent.ticket_alert_types for item in [breach, pattern]
    )
    trace = [json.loads(line) for line in (tmp_path / "agent_trace.jsonl").read_text().splitlines()]
    assert [item["tool"] for item in trace[:5]] == [
        "get_recent_readings",
        "get_sensor_stats",
        "get_sensor_stats",
        "get_sensor_stats",
        "search_sop",
    ]
    output = [json.loads(line) for line in (tmp_path / "alerts.jsonl").read_text().splitlines()]
    assert len(output) == 2
    tickets = json.loads((tmp_path / "tickets.json").read_text())
    assert len(tickets) == 1


def test_agent_run_replaces_stale_tickets(context, tmp_path: Path) -> None:
    """T-AGT-06: tickets.json holds only this run's tickets, numbered from TCK-0001."""
    config, data, incidents = context
    config = config.model_copy(deep=True)
    config.paths.outputs = str(tmp_path)
    stale = [{"ticket_id": "TCK-0099", "incident_id": "INC-9999", "alert_type": "BREACH"}]
    (tmp_path / "tickets.json").write_text(json.dumps(stale), encoding="utf-8")
    alerts = FactoryAgent(data, incidents, config).run()
    tickets = json.loads((tmp_path / "tickets.json").read_text(encoding="utf-8"))
    expected = sorted(item["ticket_id"] for item in alerts if item["ticket_id"])
    assert sorted(ticket["ticket_id"] for ticket in tickets) == expected
    assert expected == [f"TCK-{number:04d}" for number in range(1, len(expected) + 1)]
    assert all(ticket["incident_id"] != "INC-9999" for ticket in tickets)


def test_agent_records_ollama_advice_in_result_artifacts(
    context, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Configured Ollama advice is persisted as the source in the run artifacts."""
    config, data, incidents = context
    config = config.model_copy(deep=True)
    config.paths.outputs = str(tmp_path)
    config.agent.use_ollama = True

    class Response:
        def __enter__(self) -> "Response":
            return self

        def __exit__(self, *args: Any) -> None:
            return None

        def read(self) -> bytes:
            return json.dumps(
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "probable_cause": "Inspect the affected equipment",
                                "actions": ["Check sensor readings"],
                                "urgency": "Review",
                                "sop_refs": [],
                                "confidence": 0.7,
                            }
                        )
                    }
                }
            ).encode()

    monkeypatch.setattr("urllib.request.urlopen", lambda request, timeout: Response())
    alerts = FactoryAgent(data, incidents, config).run()

    assert alerts
    assert all(alert["advice"]["source"] == "ollama" for alert in alerts)
    stored_alerts = [
        json.loads(line)
        for line in (tmp_path / "alerts.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    trace = [
        json.loads(line)
        for line in (tmp_path / "agent_trace.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert all(alert["advice"]["source"] == "ollama" for alert in stored_alerts)
    assert all(
        item["result_summary"]["source"] == "ollama"
        for item in trace
        if item["tool"] == "advisor.advise"
    )
    assert all(not item["fallback"] for item in trace if item["tool"] == "advisor.advise")
