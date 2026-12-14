"""Deterministic incident orchestration, tracing, and alert output."""

import json
import time
from concurrent.futures import Executor, Future
from pathlib import Path
from typing import Any

import pandas as pd

from factory_agent.advisor import Advice, OllamaAdvisor, TemplateAdvisor
from factory_agent.config import Config, SensorName
from factory_agent.incidents import Incident
from factory_agent.tools import FactoryTools


class FactoryAgent:
    """Run approved tools and advice generation for each detected incident."""

    def __init__(
        self,
        data: pd.DataFrame,
        incidents: list[Incident],
        config: Config,
        tools: FactoryTools | None = None,
        advisor: TemplateAdvisor | OllamaAdvisor | None = None,
    ) -> None:
        """Initialize deterministic orchestration and injectable collaborators."""
        self.data = data
        self.incidents = incidents
        self.config = config
        self.tools = tools or FactoryTools(data, config)
        if advisor is None:
            from factory_agent.advisor import build_advisor

            advisor = build_advisor(config)
        self.advisor = advisor
        self.trace: list[dict[str, Any]] = []

    def _call(self, name: str, function: Any, **arguments: Any) -> Any:
        """Execute one tool and append a duration/result summary to trace."""
        started = time.perf_counter()
        result = function(**arguments)
        self.trace.append(
            {
                "tool": name,
                "arguments": arguments,
                "duration_ms": (time.perf_counter() - started) * 1000,
                "result_summary": _summary(result),
            }
        )
        return result

    def run(self) -> list[dict[str, Any]]:
        """Process incidents BREACH-first by descending score; outputs reflect this run only."""
        ordered = sorted(
            self.incidents,
            key=lambda event: (event.alert_type != "BREACH", -event.peak_score),
        )
        alerts: list[dict[str, Any]] = []
        output_dir = Path(self.config.paths.outputs)
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / "tickets.json").write_text("[]", encoding="utf-8")
        for incident in ordered:
            end_ts = str(incident.end)
            readings = self._call(
                "get_recent_readings",
                self.tools.get_recent_readings,
                end_ts=end_ts,
                n=self.config.agent.recent_readings,
            )
            stats = {
                sensor: self._call(
                    "get_sensor_stats",
                    self.tools.get_sensor_stats,
                    sensor=sensor,
                    window=self.config.agent.stats_window,
                    end_ts=end_ts,
                )
                for sensor in SENSOR_NAMES
            }
            keywords = [incident.fault_hint]
            if incident.dominant_sensor:
                keywords.append(str(incident.dominant_sensor))
            sops = self._call(
                "search_sop",
                self.tools.search_sop,
                fault_hint=incident.fault_hint,
                keywords=keywords,
            )
            context = {"recent_readings": readings, "sensor_stats": stats}
            started = time.perf_counter()
            fallback = False
            if isinstance(self.advisor, OllamaAdvisor):
                advice, fallback = self.advisor.advise(incident, sops, context)
            else:
                advice = self.advisor.advise(incident, sops)
            self.trace.append(
                {
                    "tool": "advisor.advise",
                    "arguments": {"incident_id": incident.incident_id},
                    "duration_ms": (time.perf_counter() - started) * 1000,
                    "result_summary": {"source": advice.source, "sop_refs": advice.sop_refs},
                    "fallback": fallback,
                }
            )
            advice_data = advice.model_dump()
            ticket_id = None
            if incident.alert_type in self.config.agent.ticket_alert_types:
                ticket_id = self._call(
                    "create_ticket",
                    self.tools.create_ticket,
                    incident=incident,
                    advice=advice_data,
                )
            alerts.append(
                {
                    "incident": incident.to_dict(),
                    "advice": advice_data,
                    "ticket_id": ticket_id,
                }
            )
        _write_jsonl(output_dir / "alerts.jsonl", alerts)
        _write_jsonl(output_dir / "agent_trace.jsonl", self.trace)
        return alerts


def _summary(result: Any) -> dict[str, Any]:
    """Return a compact serializable summary of a tool result."""
    if isinstance(result, list):
        return {"count": len(result)}
    if isinstance(result, dict):
        return {"keys": list(result)}
    return {"value": result}


def submit_async_advice(
    executor: Executor,
    advisor: OllamaAdvisor,
    incident: Incident,
    sops: list[dict[str, Any]],
    context: dict[str, Any],
) -> Future[tuple[Advice, bool]]:
    """Schedule optional model advice without blocking the stream caller."""
    return executor.submit(advisor.advise, incident, sops, context)


def _write_jsonl(path: Path, records: list[dict[str, Any]]) -> None:
    """Replace a JSONL output with the supplied records."""
    path.write_text(
        "".join(json.dumps(record, ensure_ascii=False, default=str) + "\n" for record in records),
        encoding="utf-8",
    )


SENSOR_NAMES: tuple[SensorName, ...] = ("temp", "pressure", "vibration")
