"""Assemble the project result contract from pipeline artifacts."""

import csv
import hashlib
import json
import subprocess
import tomllib
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from factory_agent.config import Config, load_config

RESULT_KEYS = {
    "meta",
    "data",
    "metrics",
    "incidents",
    "agent",
    "stream",
    "tests",
    "ai_usage",
    "figures",
    "model",
    "presentation",
    "report_constraints",
    "figure_data",
}
SENSORS = ("temp", "pressure", "vibration")
FAULT_NAMES = (
    "overheat",
    "pressure_spike",
    "bearing_wear",
    "sensor_stuck",
    "multi_drift",
    "variance_burst",
)


def _read_json(path: Path) -> Any:
    """Read a required JSON artifact or raise a descriptive error."""
    if not path.is_file():
        raise FileNotFoundError(f"required pipeline artifact is missing: {path}")
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    """Read a required JSON Lines artifact."""
    if not path.is_file():
        raise FileNotFoundError(f"required pipeline artifact is missing: {path}")
    records: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, start=1):
            if line.strip():
                record = json.loads(line)
                if not isinstance(record, dict):
                    raise ValueError(f"{path}:{line_number} must contain a JSON object")
                records.append(record)
    return records


def _resolve(root: Path, value: str) -> Path:
    """Resolve configured paths relative to the project root."""
    path = Path(value)
    return path if path.is_absolute() else root / path


def _numeric_total(values: list[str]) -> float | None:
    """Sum a complete numeric column; preserve unknown time as None."""
    if not values or any(value.strip() == "" for value in values):
        return None
    try:
        return sum(float(value) for value in values)
    except ValueError as error:
        raise ValueError(f"AI log contains a non-numeric time value: {values}") from error


def _read_ai_log(path: Path) -> list[dict[str, str]]:
    """Read AI usage records with the documented CSV header."""
    if not path.is_file():
        raise FileNotFoundError(f"required AI usage log is missing: {path}")
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        required = {
            "date",
            "tool",
            "free_plan_verified",
            "stage",
            "task",
            "prompt_summary",
            "outcome",
            "manual_changes",
            "minutes_with_ai",
            "minutes_estimated_without_ai",
            "evidence_path",
        }
        missing = required.difference(reader.fieldnames or [])
        if missing:
            raise ValueError(f"AI usage log is missing columns: {sorted(missing)}")
        return [dict(record) for record in reader]


def _review_counts(root: Path) -> dict[str, int]:
    """Count findings and closures from the checked-in review records."""
    first = root / "docs" / "code_review" / "round1_codex.md"
    second = root / "docs" / "code_review" / "round2_codex.md"
    cross = root / "docs" / "code_review" / "cross_review_claude.md"
    for path in (first, second, cross):
        if not path.is_file():
            raise FileNotFoundError(f"required code review record is missing: {path}")
    first_lines = first.read_text(encoding="utf-8").splitlines()
    finding_lines = [
        line
        for line in first_lines
        if line.startswith("|")
        and any(level in line for level in ("| High |", "| Medium |", "| Low |"))
    ]
    fixed = sum("Fixed" in line for line in finding_lines)
    second_text = second.read_text(encoding="utf-8")
    remaining_section = second_text.partition("## Remaining items")[2]
    remaining = sum(line.startswith("- ") for line in remaining_section.splitlines())
    return {
        "round1_issues": len(finding_lines),
        "round1_fixed": fixed,
        "round2_remaining": remaining,
    }


def _hint_accuracy(incidents: list[dict[str, Any]], source_data: pd.DataFrame) -> dict[str, Any]:
    """Compare incident hints with overlapping labeled fault events."""
    timestamps = pd.to_datetime(source_data["timestamp"])
    confusion: dict[str, dict[str, int]] = {}
    correct = 0
    evaluated = 0
    for incident in incidents:
        start = pd.Timestamp(incident["start"])
        end = pd.Timestamp(incident["end"])
        mask = timestamps.between(start, end) & source_data["label"].eq("abnormal")
        labels = source_data.loc[mask, "fault_type"]
        if labels.empty:
            continue
        truth = str(labels.mode().iloc[0])
        hint = str(incident["fault_hint"])
        confusion.setdefault(truth, {})[hint] = confusion.setdefault(truth, {}).get(hint, 0) + 1
        evaluated += 1
        correct += int(truth == hint)
    return {
        "overall": correct / evaluated if evaluated else None,
        "evaluated_incidents": evaluated,
        "confusion": confusion,
    }


def _stream_equivalence(
    incidents: list[dict[str, Any]], stream_events: list[dict[str, Any]]
) -> bool:
    """Compare final closed stream incidents with batch incident records."""
    closed = [
        record["incident"]
        for record in stream_events
        if record.get("event") == "incident_closed" and "incident" in record
    ]
    ordered_batch = sorted(incidents, key=lambda incident: incident["incident_id"])
    ordered_stream = sorted(closed, key=lambda incident: incident["incident_id"])
    return ordered_batch == ordered_stream


def _test_duration(path: Path, tests: dict[str, Any]) -> float | None:
    """Read elapsed test duration from JUnit XML when available."""
    if "duration_s" in tests:
        return float(tests["duration_s"])
    if not path.is_file():
        return None
    root = ET.parse(path).getroot()
    duration = root.attrib.get("time")
    if duration is not None:
        return float(duration)
    return None


def _figure_data(root: Path, config: Config, detections: pd.DataFrame) -> dict[str, Any]:
    """Collect plotting series into results so renderers read one source only."""
    source_path = _resolve(root, config.data.csv_path)
    if not source_path.is_file():
        raise FileNotFoundError(f"sensor source data is missing: {source_path}")
    source = pd.read_csv(source_path)
    timestamps = source["timestamp"].astype(str).tolist()
    series: dict[str, list[float | None]] = {}
    for sensor in SENSORS:
        values = pd.to_numeric(source[sensor], errors="coerce")
        values = values.mask(values.eq(config.data.error_code))
        series[sensor] = [None if pd.isna(value) else float(value) for value in values]
    return {
        "timeseries": {
            "timestamps": timestamps,
            "sensors": series,
            "abnormal": source["label"].eq("abnormal").tolist(),
        },
        "scores": {
            "timestamps": detections["timestamp"].astype(str).tolist(),
            "rule_score": [
                None if pd.isna(value) else float(value) for value in detections["rule_score"]
            ],
            "if_score": [
                None if pd.isna(value) else float(value) for value in detections["if_score"]
            ],
            "fused_score": [
                None if pd.isna(value) else float(value) for value in detections["fused_score"]
            ],
            "is_alert": detections["is_alert"].astype(bool).tolist(),
        },
    }


def validate_results(results: dict[str, Any]) -> None:
    """Reject incomplete results before reports or slides are generated."""
    missing = RESULT_KEYS.difference(results)
    if missing:
        raise ValueError(f"results.json is missing required sections: {sorted(missing)}")
    for section, keys in {
        "meta": {"generated_at", "seed", "config_hash", "git_commit", "version"},
        "data": {"n_rows", "n_abnormal", "abnormal_ratio", "fault_counts", "group_counts"},
        "metrics": {"row_level", "event_level", "per_fault", "per_group", "hint_accuracy"},
        "agent": {"n_incidents", "n_tickets", "advisor_source_counts", "prompt_versions"},
        "stream": {"equivalent_to_batch", "per_row_ms_p50", "per_row_ms_p95", "warmup_rows"},
        "tests": {"total", "passed", "failed", "skipped", "coverage_percent", "duration_s"},
        "ai_usage": {"entries", "tools", "total_minutes_with_ai", "estimated_saving_ratio"},
    }.items():
        section_missing = keys.difference(results.get(section, {}))
        if section_missing:
            raise ValueError(
                f"results.json section {section!r} is missing: {sorted(section_missing)}"
            )


def build_results(config_path: str | Path = "config.yaml") -> dict[str, Any]:
    """Assemble, validate, and write the single-source results.json artifact."""
    config_file = Path(config_path).resolve()
    root = config_file.parent
    config = load_config(config_file)
    output_dir = _resolve(root, config.paths.outputs)
    quality = _read_json(output_dir / "data_quality.json")
    evaluation = _read_json(output_dir / "evaluation.json")
    incidents_raw = _read_json(output_dir / "incidents.json")
    tickets = _read_json(output_dir / "tickets.json")
    latency = _read_json(output_dir / "stream_latency.json")
    test_stats = _read_json(output_dir / "test_results.json")
    detections_path = output_dir / "detections.csv"
    if not detections_path.is_file():
        raise FileNotFoundError(f"required pipeline artifact is missing: {detections_path}")
    detections = pd.read_csv(detections_path)
    alerts = _read_jsonl(output_dir / "alerts.jsonl")
    trace = _read_jsonl(output_dir / "agent_trace.jsonl")
    stream_events = _read_jsonl(output_dir / "stream_events.jsonl")
    ai_log = _read_ai_log(_resolve(root, config.paths.ai_log))
    source_path = _resolve(root, config.data.csv_path)
    source_data = pd.read_csv(source_path)
    coverage = _read_json(output_dir / "coverage.json")
    junit_path = output_dir / "junit.xml"

    alerts_by_id = {record.get("incident", {}).get("incident_id"): record for record in alerts}
    incidents = []
    for incident in incidents_raw:
        advice_record = alerts_by_id.get(incident["incident_id"], {})
        incidents.append(
            {
                **incident,
                "advice": advice_record.get("advice"),
                "ticket_id": advice_record.get("ticket_id"),
            }
        )

    fused = evaluation["fused"]
    row_level = {
        name: {
            "precision": evaluation[name]["row"]["precision"],
            "recall": evaluation[name]["row"]["recall"],
            "f1": evaluation[name]["row"]["f1"],
            "fpr": evaluation[name]["row"]["fpr"],
            "confusion": evaluation[name]["row"]["confusion_matrix"],
        }
        for name in ("threshold_only", "if_only", "fused")
    }
    row_level["threshold"] = row_level.pop("threshold_only")
    row_level["iforest"] = row_level.pop("if_only")
    fault_recall = fused["fault_recall"]
    fault_delay = fused["event"].get("by_fault", {})
    lead_time = fused.get("lead_time", {})
    per_fault = {
        fault: {
            "recall": fault_recall.get(fault),
            "mean_delay_rows": fault_delay.get(fault, {}).get("mean_delay_rows"),
            "lead_time_median_rows": lead_time.get(fault, {}).get("median_rows"),
        }
        for fault in FAULT_NAMES
    }
    per_group = {
        group: {
            method: {"recall": evaluation[method]["group_recall"].get(group)}
            for method in ("threshold_only", "if_only", "fused")
        }
        for group in ("threshold_visible", "threshold_blind")
    }
    per_group["threshold_visible"]["threshold"] = per_group["threshold_visible"].pop(
        "threshold_only"
    )
    per_group["threshold_visible"]["iforest"] = per_group["threshold_visible"].pop("if_only")
    per_group["threshold_blind"]["threshold"] = per_group["threshold_blind"].pop("threshold_only")
    per_group["threshold_blind"]["iforest"] = per_group["threshold_blind"].pop("if_only")

    time_with = _numeric_total([record["minutes_with_ai"] for record in ai_log])
    time_without = _numeric_total([record["minutes_estimated_without_ai"] for record in ai_log])
    ratio = 1.0 - time_with / time_without if time_with is not None and time_without else None
    reviews = _review_counts(root)
    prompt_file = output_dir / "prompt_comparison.json"
    prompt_versions = (
        _read_json(prompt_file)
        if prompt_file.is_file()
        else evaluation.get("prompt_versions", {"status": "missing"})
    )
    abnormal_count = sum(value for key, value in quality["fault_counts"].items() if key != "normal")
    missing_cells = sum(quality["missing_by_column"].get(sensor, 0) for sensor in SENSORS)
    error_codes = sum(quality["error_codes_by_sensor"].values())
    unfilled = sum(quality["unresolved_by_sensor"].values())
    resolved = sum(quality["imputed_by_sensor"].values())
    total_rows = int(quality["total_rows"])
    config_bytes = config_file.read_bytes()
    project_file = root / "pyproject.toml"
    project_metadata = tomllib.loads(project_file.read_text(encoding="utf-8"))["project"]
    git_commit: str | None = None
    try:
        git_commit = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=root,
            capture_output=True,
            check=True,
            text=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        pass

    slide_minutes = [0.5, 1, 1.5, 1.5, 1.5, 1.5, 3, 1, 0.5, 2, 1, 0.5]
    coverage_percent = float(
        test_stats.get("coverage_percent", coverage.get("totals", {}).get("percent_covered"))
    )
    results: dict[str, Any] = {
        "meta": {
            "generated_at": datetime.now(UTC).isoformat(),
            "seed": config.seed,
            "config_hash": hashlib.sha1(config_bytes).hexdigest(),
            "git_commit": git_commit,
            "version": str(project_metadata["version"]),
        },
        "data": {
            "n_rows": total_rows,
            "n_abnormal": abnormal_count,
            "abnormal_ratio": abnormal_count / total_rows if total_rows else 0.0,
            "missing_cells": missing_cells,
            "error_codes": error_codes,
            "filled_by_ffill": resolved,
            "unfilled": unfilled,
            "unscorable": int(quality["unscorable_rows"]),
            "fault_counts": {
                fault: int(quality["fault_counts"].get(fault, 0)) for fault in FAULT_NAMES
            },
            "group_counts": {
                group: int(quality["fault_group_counts"].get(group, 0))
                for group in ("threshold_visible", "threshold_blind")
            },
            "fault_group_types": {
                group: list(faults) for group, faults in config.fault_groups.items()
            },
        },
        "model": {
            "n_estimators": config.detector.n_estimators,
            "fusion": config.detector.fusion,
            "alert_threshold": evaluation["alert_threshold"],
            "hard_breach_floor": config.detector.hard_breach_floor,
            "rolling_window": config.preprocess.rolling_window,
            "event_tolerance_rows": config.eval.event_tolerance_rows,
        },
        "metrics": {
            "row_level": row_level,
            "event_level": {
                "events_total": fused["event"]["total_events"],
                "events_detected": fused["event"]["detected_events"],
                "detection_rate": fused["event"]["detection_rate"],
                "mean_delay_rows": fused["event"]["mean_delay_rows"],
                "max_delay_rows": fused["event"]["max_delay_rows"],
                "tolerance_rows": config.eval.event_tolerance_rows,
                "false_alert_incidents_per_100_normal": fused["event"][
                    "false_incidents_per_100_normal_rows"
                ],
            },
            "per_fault": per_fault,
            "per_group": per_group,
            "hint_accuracy": _hint_accuracy(incidents_raw, source_data),
            "robustness": evaluation["robustness"],
            "ablation": [
                {"name": name, **variant} for name, variant in evaluation["ablation"].items()
            ],
            "targets": {
                "fused_f1": 0.75,
                "threshold_visible_recall": 0.85,
                "threshold_blind_recall": 0.70,
                "event_detection_rate": 0.90,
                "threshold_blind_event_detection_rate": 0.80,
                "mean_delay_rows": 3,
                "false_incidents_per_100_normal_rows": config.eval.max_false_incidents_per_100,
                "robustness_f1_std": 0.08,
            },
        },
        "incidents": incidents,
        "agent": {
            "n_incidents": len(incidents),
            "n_tickets": len(tickets),
            "advisor_source_counts": {
                source: sum(record.get("advice", {}).get("source") == source for record in alerts)
                for source in ("template", "ollama")
            },
            "fallback_count": sum(bool(record.get("fallback")) for record in trace),
            "tool_call_counts": {
                name: sum(record.get("tool") == name for record in trace)
                for name in sorted({str(record.get("tool")) for record in trace})
            },
            "mean_latency_ms": (
                sum(float(record["duration_ms"]) for record in trace) / len(trace)
                if trace
                else None
            ),
            "prompt_versions": prompt_versions,
        },
        "stream": {
            "equivalent_to_batch": _stream_equivalence(incidents_raw, stream_events),
            "per_row_ms_p50": latency["p50_ms"],
            "per_row_ms_p95": latency["p95_ms"],
            "warmup_rows": config.data.baseline_rows,
        },
        "tests": {
            "total": int(test_stats["tests"]),
            "passed": int(
                test_stats["tests"]
                - test_stats["failures"]
                - test_stats["errors"]
                - test_stats["skipped"]
            ),
            "failed": int(test_stats["failures"] + test_stats["errors"]),
            "skipped": int(test_stats["skipped"]),
            "coverage_percent": coverage_percent,
            "duration_s": _test_duration(junit_path, test_stats),
        },
        "ai_usage": {
            "entries": len(ai_log),
            "tools": sorted({record["tool"] for record in ai_log}),
            "total_minutes_with_ai": time_with,
            "total_minutes_estimated_without_ai": time_without,
            "estimated_saving_ratio": ratio,
            "by_stage": {
                stage: sum(record["stage"] == stage for record in ai_log)
                for stage in sorted({record["stage"] for record in ai_log})
            },
            "code_review": reviews,
            "free_plan_evidence": [
                record["evidence_path"]
                for record in ai_log
                if record["free_plan_verified"] == "yes" and record["evidence_path"]
            ],
        },
        "figures": {
            "timeseries": str(Path(config.paths.figures) / "timeseries.png"),
            "scores": str(Path(config.paths.figures) / "scores.png"),
            "metrics": str(Path(config.paths.figures) / "metrics_compare.png"),
            "confusion": str(Path(config.paths.figures) / "confusion.png"),
            "per_fault": str(Path(config.paths.figures) / "per_fault_recall.png"),
            "architecture": str(Path(config.paths.figures) / "architecture.png"),
        },
        "presentation": {
            "language": "zh-TW",
            "slide_minutes": slide_minutes,
            "duration_min": sum(slide_minutes),
        },
        "report_constraints": {"max_pages": 3, "figure_width_percent": 45},
        "figure_data": _figure_data(root, config, detections),
    }
    validate_results(results)
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "results.json").write_text(
        json.dumps(results, indent=2, ensure_ascii=False, allow_nan=False), encoding="utf-8"
    )
    return results
