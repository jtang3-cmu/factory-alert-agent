"""Deterministic tools used by the factory alert agent."""

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import yaml

from factory_agent.config import Config, SensorName
from factory_agent.incidents import Incident


class FactoryTools:
    """Expose bounded sensor, SOP, and ticket operations."""

    def __init__(self, data: pd.DataFrame, config: Config) -> None:
        """Initialize tools with cleaned sensor data and project configuration."""
        self.data = data.reset_index(drop=True).copy()
        self.config = config
        sop_path = Path(config.paths.sop)
        with sop_path.open(encoding="utf-8") as stream:
            self.sops: list[dict[str, Any]] = yaml.safe_load(stream)

    def get_recent_readings(self, end_ts: str, n: int) -> list[dict[str, Any]]:
        """Return at most n readings up to and including end_ts."""
        if n <= 0:
            raise ValueError("n must be positive")
        timestamps = pd.to_datetime(self.data["timestamp"])
        end = pd.Timestamp(end_ts)
        rows = self.data.loc[timestamps.le(end)].tail(n)
        sensor_columns = {
            sensor: f"{sensor}_clean" if f"{sensor}_clean" in rows else sensor
            for sensor in SENSOR_NAMES
        }
        selected = rows.loc[:, ["timestamp", *sensor_columns.values()]].rename(
            columns={value: key for key, value in sensor_columns.items()}
        )
        return json.loads(selected.to_json(orient="records", date_format="iso"))

    def get_sensor_stats(
        self, sensor: SensorName, window: int, end_ts: str
    ) -> dict[str, float | None]:
        """Summarize a sensor over a trailing causal window."""
        if window <= 0:
            raise ValueError("window must be positive")
        column = f"{sensor}_clean" if f"{sensor}_clean" in self.data else sensor
        timestamps = pd.to_datetime(self.data["timestamp"])
        end = pd.Timestamp(end_ts)
        rows = self.data.loc[timestamps.le(end)].tail(window)
        values = pd.to_numeric(rows[column], errors="coerce").dropna().to_numpy(dtype=float)
        if not len(values):
            return {"mean": None, "std": None, "max": None, "slope_per_min": None}
        slope = float(np.polyfit(np.arange(len(values), dtype=float), values, 1)[0])
        return {
            "mean": float(np.mean(values)),
            "std": float(np.std(values)),
            "max": float(np.max(values)),
            "slope_per_min": slope / self.config.data.interval_minutes,
        }

    def search_sop(self, fault_hint: str, keywords: list[str]) -> list[dict[str, Any]]:
        """Return up to two SOPs, prioritizing exact fault type matches."""
        exact = [entry for entry in self.sops if fault_hint in entry["fault_types"]]
        if exact:
            return exact[:2]
        terms = {term.casefold() for term in keywords}
        ranked = sorted(
            self.sops,
            key=lambda entry: sum(
                term in " ".join([entry["title"], *entry["keywords"]]).casefold() for term in terms
            ),
            reverse=True,
        )
        return [
            entry
            for entry in ranked[:2]
            if any(
                term in " ".join([entry["title"], *entry["keywords"]]).casefold() for term in terms
            )
        ]

    def create_ticket(self, incident: Incident, advice: dict[str, Any]) -> str:
        """Append a ticket record and return its deterministic identifier."""
        path = Path(self.config.paths.outputs) / "tickets.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        tickets = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
        existing = next(
            (ticket for ticket in tickets if ticket["incident_id"] == incident.incident_id),
            None,
        )
        ticket_id = (
            str(existing["ticket_id"]) if existing is not None else f"TCK-{len(tickets) + 1:04d}"
        )
        if existing is not None:
            tickets.remove(existing)
        tickets.append(
            {
                "ticket_id": ticket_id,
                "incident_id": incident.incident_id,
                "alert_type": incident.alert_type,
                "advice": advice,
            }
        )
        path.write_text(
            json.dumps(tickets, indent=2, ensure_ascii=False, default=str), encoding="utf-8"
        )
        return ticket_id


SENSOR_NAMES: tuple[SensorName, ...] = ("temp", "pressure", "vibration")
