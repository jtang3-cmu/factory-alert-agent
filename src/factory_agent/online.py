"""Causal row-by-row replay using the batch detector's scoring functions."""

from typing import Any

import pandas as pd

from factory_agent.config import Config
from factory_agent.detector import IForestModel, fuse, iforest_scores, threshold_check
from factory_agent.incidents import SENSORS, Incident, _incident_for_range


class OnlineDetector:
    """Score preprocessed rows incrementally and maintain incident state."""

    def __init__(self, model: IForestModel, cfg: Config) -> None:
        """Initialize frozen batch model and empty causal replay state."""
        self.model = model
        self.cfg = cfg
        self.rows: list[dict[str, Any]] = []
        self.scores: list[dict[str, Any]] = []
        self.pattern_run = 0
        self.active = False
        self.non_alert_run = 0
        self.closed_incidents = 0
        self.incident_start = 0
        self.last_alert = 0

    def update(self, row: dict[str, Any]) -> list[dict[str, Any]]:
        """Process one preprocessed row and emit scoring/state events."""
        safe_row = {
            str(key): value for key, value in row.items() if key not in {"label", "fault_type"}
        }
        frame = pd.DataFrame([safe_row])
        rule = threshold_check(frame, self.cfg)
        if_score = iforest_scores(self.model, frame)
        result = fuse(rule, if_score, self.cfg)
        is_alert = bool(result.iloc[0]["is_alert"])
        alert_type = result.iloc[0]["alert_type"]
        if is_alert and alert_type == "PATTERN":
            self.pattern_run += 1
            result.loc[result.index[0], "escalated"] = (
                self.cfg.detector.pattern_escalate_rows > 0
                and self.pattern_run > self.cfg.detector.pattern_escalate_rows
            )
        else:
            self.pattern_run = 0
        scored = rule.join(result.drop(columns="if_score"))
        scored["if_score"] = if_score
        self.rows.append(safe_row)
        self.scores.append({str(key): value for key, value in scored.iloc[0].to_dict().items()})
        output = {
            "scored": bool(scored.iloc[0]["scored"]),
            "fused_score": _finite_or_none(scored.iloc[0]["fused_score"]),
            "is_alert": is_alert,
            "alert_type": alert_type,
            "escalated": bool(scored.iloc[0]["escalated"]),
        }
        events: list[dict[str, Any]] = [{"event": "scored", **output}]
        if is_alert:
            self.non_alert_run = 0
            self.last_alert = len(self.rows) - 1
            if not self.active:
                self.active = True
                self.incident_start = self.last_alert
                events.append({"event": "incident_opened", "incident": self._current_incident()})
            else:
                events.append({"event": "incident_updated", "incident": self._current_incident()})
        elif self.active:
            self.non_alert_run += 1
            if self.non_alert_run >= self.cfg.detector.incident_gap + 1:
                final = self._current_incident()
                events.append({"event": "incident_closed", "incident": final})
                self.closed_incidents += 1
                self.active = False
                self.non_alert_run = 0
        return events

    def close(self) -> list[dict[str, Any]]:
        """Close an incident left open at end of stream replay."""
        if not self.active:
            return []
        final = self._current_incident()
        self.active = False
        self.non_alert_run = 0
        self.closed_incidents += 1
        return [{"event": "incident_closed", "incident": final}]

    def _context_start(self) -> int:
        """Find the earliest row the open incident's causal ETA trend can reach.

        The batch ETA uses the last ``trend_window`` non-missing readings up to the
        incident start, so the slice must reach back far enough for every sensor.
        """
        needed = self.cfg.detector.trend_window
        counts = dict.fromkeys(SENSORS, 0)
        position = self.incident_start
        while position > 0 and min(counts.values()) < needed:
            row = self.rows[position]
            for sensor in SENSORS:
                value = row.get(f"{sensor}_clean", row.get(sensor))
                if value is not None and pd.notna(value):
                    counts[sensor] += 1
            if min(counts.values()) >= needed:
                return position
            position -= 1
        return position

    def _current_incident(self) -> Incident:
        """Summarize the open incident from its own rows plus bounded trend history."""
        context = self._context_start()
        stop = self.last_alert + 1
        data = pd.DataFrame(self.rows[context:stop])
        score = pd.DataFrame(self.scores[context:stop], index=data.index)
        return _incident_for_range(
            data,
            score,
            self.incident_start - context,
            self.last_alert - context,
            self.closed_incidents + 1,
            self.cfg,
        )


def _finite_or_none(value: Any) -> float | None:
    """Convert a score to JSON-safe float or None."""
    return float(value) if pd.notna(value) else None
