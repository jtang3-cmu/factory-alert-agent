"""Row, event, fault-group, and development-threshold evaluation."""

from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import numpy as np
import pandas as pd

from factory_agent.config import Config, FaultName
from factory_agent.detector import (
    FEATURE_COLUMNS,
    fit_iforest,
    fuse,
    iforest_scores,
    threshold_check,
)
from factory_agent.generator import generate_sensor_data
from factory_agent.incidents import SENSORS, Incident, build_incidents
from factory_agent.preprocess import preprocess_sensor_data

DEVELOPMENT_SEEDS = tuple(range(100, 110))


def _scorable_mask(data: pd.DataFrame) -> pd.Series:
    """Return rows eligible for detector evaluation."""
    if "unscorable" not in data:
        return pd.Series(True, index=data.index)
    return ~data["unscorable"].astype(bool)


def _row_metrics(actual: pd.Series, predicted: pd.Series) -> dict[str, Any]:
    """Calculate binary row metrics and a fixed-order confusion matrix."""
    truth = actual.astype(bool).to_numpy()
    prediction = predicted.astype(bool).to_numpy()
    tn = int((~truth & ~prediction).sum())
    fp = int((~truth & prediction).sum())
    fn = int((truth & ~prediction).sum())
    tp = int((truth & prediction).sum())
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    fpr = fp / (fp + tn) if fp + tn else 0.0
    return {
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "fpr": fpr,
        "confusion_matrix": [[tn, fp], [fn, tp]],
    }


def _ground_truth_events(data: pd.DataFrame) -> list[tuple[int, int, FaultName]]:
    """Extract contiguous abnormal fault runs from evaluation-only labels."""
    faults = data["fault_type"].to_numpy()
    labels = data["label"].eq("abnormal").to_numpy()
    events: list[tuple[int, int, FaultName]] = []
    start: int | None = None
    active_fault: str | None = None
    for position in range(len(data) + 1):
        current_fault = (
            str(faults[position])
            if position < len(data) and labels[position] and faults[position] != "normal"
            else None
        )
        if current_fault != active_fault:
            if start is not None and active_fault is not None:
                events.append((start, position - 1, active_fault))  # type: ignore[arg-type]
            start = position if current_fault is not None else None
            active_fault = current_fault
    return events


def _alert_runs(alerts: np.ndarray, gap: int) -> list[tuple[int, int]]:
    """Group alert positions when no-alert gaps do not exceed gap."""
    positions = np.flatnonzero(alerts)
    if len(positions) == 0:
        return []
    runs: list[tuple[int, int]] = []
    start = previous = int(positions[0])
    for value in positions[1:]:
        position = int(value)
        if position - previous - 1 > gap:
            runs.append((start, previous))
            start = position
        previous = position
    runs.append((start, previous))
    return runs


def _event_metrics(
    data: pd.DataFrame,
    predicted: pd.Series,
    incidents: list[Incident],
    cfg: Config,
) -> dict[str, Any]:
    """Calculate tolerance-based event detection and false-incident metrics."""
    tolerance = cfg.eval.event_tolerance_rows
    events = _ground_truth_events(data)
    alert_array = predicted.fillna(False).to_numpy(dtype=bool)
    alert_positions = np.flatnonzero(alert_array)
    delays: list[int] = []
    hits = 0
    for start, end, _ in events:
        matches = alert_positions[
            (alert_positions >= start - tolerance) & (alert_positions <= end + tolerance)
        ]
        if len(matches):
            hits += 1
            delays.append(int(matches[0]) - start)
    by_fault: dict[str, dict[str, Any]] = {}
    for fault in cfg.faults:
        fault_events = [event for event in events if event[2] == fault]
        fault_delays: list[int] = []
        fault_hits = 0
        for start, end, _ in fault_events:
            matches = alert_positions[
                (alert_positions >= start - tolerance) & (alert_positions <= end + tolerance)
            ]
            if len(matches):
                fault_hits += 1
                fault_delays.append(int(matches[0]) - start)
        by_fault[fault] = {
            "detected_events": fault_hits,
            "total_events": len(fault_events),
            "detection_rate": fault_hits / len(fault_events) if fault_events else 0.0,
            "mean_delay_rows": float(np.mean(fault_delays)) if fault_delays else None,
        }
    event_ranges = [(start - tolerance, end + tolerance) for start, end, _ in events]
    false_incidents = 0
    for incident in incidents:
        start_values = np.flatnonzero(data["timestamp"].eq(incident.start).to_numpy())
        end_values = np.flatnonzero(data["timestamp"].eq(incident.end).to_numpy())
        if len(start_values) == 0 or len(end_values) == 0:
            continue
        start, end = int(start_values[0]), int(end_values[0])
        overlaps = any(
            start <= event_end and end >= event_start for event_start, event_end in event_ranges
        )
        if not overlaps:
            false_incidents += 1
    normal_rows = int((data["label"].eq("normal") & _scorable_mask(data)).sum())
    return {
        "detected_events": hits,
        "total_events": len(events),
        "detection_rate": hits / len(events) if events else 0.0,
        "mean_delay_rows": float(np.mean(delays)) if delays else None,
        "max_delay_rows": max(delays) if delays else None,
        "false_incidents": false_incidents,
        "false_incidents_per_100_normal_rows": (
            false_incidents * 100.0 / normal_rows if normal_rows else 0.0
        ),
        "by_fault": by_fault,
    }


def _fault_metrics(
    data: pd.DataFrame, predicted: pd.Series, cfg: Config
) -> tuple[dict[str, float], dict[str, float]]:
    """Calculate recall by fault type and configured evaluation group."""
    scorable = _scorable_mask(data)
    by_fault: dict[str, float] = {}
    for fault in cfg.faults:
        mask = data["fault_type"].eq(fault) & data["label"].eq("abnormal") & scorable
        count = int(mask.sum())
        by_fault[fault] = float(predicted[mask].sum() / count) if count else 0.0
    by_group: dict[str, float] = {}
    for group, fault_names in cfg.fault_groups.items():
        mask = data["fault_type"].isin(fault_names) & data["label"].eq("abnormal") & scorable
        count = int(mask.sum())
        by_group[group] = float(predicted[mask].sum() / count) if count else 0.0
    return by_fault, by_group


def _lead_times(
    data: pd.DataFrame,
    predicted: pd.Series,
    threshold: pd.DataFrame,
    cfg: Config,
) -> dict[str, dict[str, Any]]:
    """Calculate alert lead time relative to the first hard breach per visible event."""
    alerts = np.flatnonzero(predicted.fillna(False).to_numpy(dtype=bool))
    breaches = threshold["hard_breach"].fillna(False).to_numpy(dtype=bool)
    events = _ground_truth_events(data)
    output: dict[str, dict[str, Any]] = {}
    for fault in cfg.fault_groups["threshold_visible"]:
        values: list[int] = []
        for start, end, event_fault in events:
            if event_fault != fault:
                continue
            event_breaches = np.flatnonzero(breaches[start : end + 1])
            if len(event_breaches) == 0:
                continue
            first_breach = start + int(event_breaches[0])
            candidates = alerts[
                (alerts >= start - cfg.eval.event_tolerance_rows)
                & (alerts <= end + cfg.eval.event_tolerance_rows)
            ]
            if len(candidates):
                values.append(first_breach - int(candidates[0]))
        output[fault] = {
            "events": len(values),
            "median_rows": float(np.median(values)) if values else None,
            "values_rows": values,
        }
    return output


def _method_incidents(
    data: pd.DataFrame,
    threshold: pd.DataFrame,
    predicted: pd.Series,
    scores: pd.Series,
    alert_types: pd.Series,
    method: str,
    cfg: Config,
) -> list[Incident]:
    """Build incidents for one evaluation method."""
    base = threshold.copy()
    if method == "if_only":
        base["hard_breach"] = False
        for column in ("breach_temp", "breach_pressure", "breach_vibration"):
            if column in base:
                base[column] = False
    base["is_alert"] = predicted.astype(bool)
    base["fused_score"] = scores
    retained_alert_types = alert_types.astype(object).copy()
    retained_alert_types.loc[~base["is_alert"]] = None
    base["alert_type"] = retained_alert_types
    base["escalated"] = False
    return build_incidents(data, base, cfg)


def evaluate_methods(
    data: pd.DataFrame,
    threshold: pd.DataFrame,
    if_scores: pd.Series,
    fused: pd.DataFrame,
    cfg: Config,
) -> dict[str, Any]:
    """Compare threshold-only, IF-only, and fused predictions."""
    if not (data.index.equals(threshold.index) and data.index.equals(if_scores.index)):
        raise ValueError("data, threshold, and IF rows must have identical indices")
    scorable = _scorable_mask(data)
    actual = data["label"].eq("abnormal") & scorable
    threshold_prediction = threshold["hard_breach"].astype(bool) & scorable
    if_prediction = if_scores.ge(cfg.detector.alert_threshold).fillna(False) & scorable
    fused_prediction = fused["is_alert"].astype(bool) & scorable
    methods = {
        "threshold_only": (threshold_prediction, threshold["rule_score"]),
        "if_only": (if_prediction, if_scores),
        "fused": (fused_prediction, fused["fused_score"]),
    }
    results: dict[str, Any] = {}
    for method, (prediction, scores) in methods.items():
        if method == "threshold_only":
            method_alert_types = pd.Series("BREACH", index=data.index, dtype=object)
        elif method == "if_only":
            method_alert_types = pd.Series("PATTERN", index=data.index, dtype=object)
        else:
            method_alert_types = fused["alert_type"]
        incidents = _method_incidents(
            data, threshold, prediction, scores, method_alert_types, method, cfg
        )
        fault_recall, group_recall = _fault_metrics(data, prediction, cfg)
        results[method] = {
            "row": _row_metrics(actual, prediction & scorable),
            "event": _event_metrics(data, prediction & scorable, incidents, cfg),
            "fault_recall": fault_recall,
            "group_recall": group_recall,
            "lead_time": _lead_times(data, prediction, threshold, cfg),
        }
    results["notes"] = {
        "threshold_blind_threshold_only": (
            "Recall is 0 by construction; this is a data design property, not a finding."
        )
    }
    return results


def _false_incidents(
    scores: np.ndarray,
    event_mask: np.ndarray,
    threshold: float,
    gap: int,
) -> int:
    """Count predicted alert runs that do not overlap tolerance-expanded events."""
    runs = _alert_runs(scores >= threshold, gap)
    return sum(not event_mask[start : end + 1].any() for start, end in runs)


def tune_alert_threshold(cfg: Config) -> tuple[float, dict[str, Any]]:
    """Maximize development F1 while satisfying the false-incident target."""
    all_scores: list[np.ndarray] = []
    all_events: list[np.ndarray] = []
    all_truth: list[np.ndarray] = []
    normal_rows = 0
    with TemporaryDirectory(prefix="factory-alert-tune-") as temp_dir:
        for seed in DEVELOPMENT_SEEDS:
            seed_config = cfg.model_copy(update={"seed": seed})
            generated = generate_sensor_data(
                seed_config, Path(temp_dir) / f"sensor_data_{seed}.csv"
            )
            processed, _ = preprocess_sensor_data(generated, seed_config)
            baseline_mask = (processed.index < cfg.data.baseline_rows) & ~processed["unscorable"]
            model = fit_iforest(processed.loc[baseline_mask], seed_config)
            scoring_data = processed.copy()
            scoring_data.loc[scoring_data.index < cfg.data.baseline_rows, "unscorable"] = True
            rule = threshold_check(scoring_data, seed_config)
            scores = iforest_scores(model, scoring_data)
            fused = fuse(rule, scores, seed_config)
            score_values = fused["fused_score"].to_numpy(dtype=float)
            event_mask = np.zeros(len(processed), dtype=bool)
            for start, end, _ in _ground_truth_events(scoring_data):
                left = max(0, start - cfg.eval.event_tolerance_rows)
                right = min(len(scoring_data), end + cfg.eval.event_tolerance_rows + 1)
                event_mask[left:right] = True
            scorable = _scorable_mask(scoring_data).to_numpy(dtype=bool)
            score_values[~scorable] = np.nan
            all_scores.append(score_values)
            all_events.append(event_mask & scorable)
            all_truth.append((scoring_data["label"].eq("abnormal") & scorable).to_numpy(dtype=bool))
            normal_rows += int((scoring_data["label"].eq("normal") & scorable).sum())

    separator = np.full(cfg.detector.incident_gap + 1, np.nan)
    event_separator = np.zeros(cfg.detector.incident_gap + 1, dtype=bool)
    pooled_scores = np.concatenate(
        [
            part
            for pair in zip(all_scores, [separator] * len(all_scores), strict=False)
            for part in pair
        ]
    )
    pooled_events = np.concatenate(
        [
            part
            for pair in zip(all_events, [event_separator] * len(all_events), strict=False)
            for part in pair
        ]
    )
    pooled_truth = np.concatenate(
        [
            part
            for pair in zip(
                all_truth,
                [np.zeros_like(event_separator) for _ in all_truth],
                strict=False,
            )
            for part in pair
        ]
    )
    candidates = np.unique(pooled_scores[np.isfinite(pooled_scores)])
    candidates = np.unique(np.append(candidates, 1.0))
    selected = 1.0
    selected_count = 0
    selected_f1 = -1.0
    for candidate in np.sort(candidates):
        count = _false_incidents(
            pooled_scores, pooled_events, float(candidate), cfg.detector.incident_gap
        )
        false_rate = count * 100.0 / normal_rows if normal_rows else 0.0
        if false_rate <= cfg.eval.max_false_incidents_per_100:
            predictions = pd.Series(pooled_scores >= candidate)
            truth = pd.Series(pooled_truth)
            f1 = _row_metrics(truth, predictions)["f1"]
            if f1 > selected_f1 or (f1 == selected_f1 and candidate > selected):
                selected = float(candidate)
                selected_count = count
                selected_f1 = f1
    return selected, {
        "development_seeds": list(DEVELOPMENT_SEEDS),
        "false_incidents": selected_count,
        "normal_rows": normal_rows,
        "development_row_f1": selected_f1,
        "false_incidents_per_100_normal_rows": (
            selected_count * 100.0 / normal_rows if normal_rows else 0.0
        ),
    }


def _fit_and_score(
    processed: pd.DataFrame,
    cfg: Config,
    without_rolling_features: bool = False,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.Series, pd.DataFrame]:
    """Fit on baseline and return baseline-masked rule, IF, and fused scores."""
    features = processed.copy()
    if without_rolling_features:
        rolling_columns = [column for column in FEATURE_COLUMNS if column.startswith("rstd_")]
        features.loc[:, rolling_columns] = 0.0
    baseline_mask = (features.index < cfg.data.baseline_rows) & ~features["unscorable"]
    model = fit_iforest(features.loc[baseline_mask], cfg)
    scoring_data = features.copy()
    scoring_data.loc[scoring_data.index < cfg.data.baseline_rows, "unscorable"] = True
    rule = threshold_check(scoring_data, cfg)
    scores = iforest_scores(model, scoring_data)
    fused = fuse(rule, scores, cfg)
    return scoring_data, rule, scores, fused


def evaluate_robustness(cfg: Config) -> dict[str, Any]:
    """Evaluate fused row F1 across configured unseen robustness seeds."""
    seeds = list(
        range(
            cfg.eval.robustness_seed_start,
            cfg.eval.robustness_seed_start + cfg.eval.robustness_seed_count,
        )
    )
    values: list[float] = []
    with TemporaryDirectory(prefix="factory-alert-robustness-") as temp_dir:
        for seed in seeds:
            seed_cfg = cfg.model_copy(update={"seed": seed})
            raw = generate_sensor_data(seed_cfg, Path(temp_dir) / f"seed-{seed}.csv")
            processed, _ = preprocess_sensor_data(raw, seed_cfg)
            data, rule, scores, fused = _fit_and_score(processed, seed_cfg)
            result = evaluate_methods(data, rule, scores, fused, seed_cfg)
            values.append(float(result["fused"]["row"]["f1"]))
    return {
        "seeds": seeds,
        "f1_by_seed": values,
        "f1_mean": float(np.mean(values)) if values else 0.0,
        "f1_std": float(np.std(values)) if values else 0.0,
    }


def evaluate_ablations(cfg: Config) -> dict[str, Any]:
    """Compare the six evaluation methods and feature/fusion ablations on seed 42."""
    raw = generate_sensor_data(cfg)
    processed, _ = preprocess_sensor_data(raw, cfg)
    data, rule, scores, fused = _fit_and_score(processed, cfg)
    base_metrics = evaluate_methods(data, rule, scores, fused, cfg)
    results: dict[str, Any] = {
        "threshold_only": base_metrics["threshold_only"],
        "if_only": base_metrics["if_only"],
        "fused_max": base_metrics["fused"],
    }

    weighted_detector = cfg.detector.model_copy(update={"fusion": "weighted"})
    weighted_cfg = cfg.model_copy(update={"detector": weighted_detector})
    weighted_threshold, _ = tune_alert_threshold(weighted_cfg)
    weighted_cfg = weighted_cfg.model_copy(
        update={
            "detector": weighted_detector.model_copy(update={"alert_threshold": weighted_threshold})
        }
    )
    weighted = fuse(rule, scores, weighted_cfg)
    results["fused_weighted"] = evaluate_methods(data, rule, scores, weighted, weighted_cfg)[
        "fused"
    ]
    results["fused_weighted"]["alert_threshold"] = weighted_threshold
    results["fused_weighted"]["threshold_note"] = (
        "re-tuned on development seeds for weighted fusion"
    )

    rolling_data, rolling_rule, rolling_scores, rolling_fused = _fit_and_score(
        processed, cfg, without_rolling_features=True
    )
    results["without_rolling_features"] = evaluate_methods(
        rolling_data, rolling_rule, rolling_scores, rolling_fused, cfg
    )["fused"]

    floor_detector = cfg.detector.model_copy(update={"hard_breach_floor": 0.0})
    floor_cfg = cfg.model_copy(update={"detector": floor_detector})
    no_floor = fuse(rule, scores, floor_cfg)
    results["without_hard_breach_floor"] = evaluate_methods(
        data, rule, scores, no_floor, floor_cfg
    )["fused"]
    return results


def evaluate_prompt_versions(cfg: Config) -> dict[str, Any]:
    """Compare configured advisor prompts on a fixed incident sample when enabled."""
    missing = [path for path in cfg.agent.prompt_versions.values() if not Path(path).is_file()]
    if missing:
        raise FileNotFoundError(f"advisor prompt files not found: {missing}")
    if not cfg.agent.use_ollama:
        return {
            "status": "skipped",
            "reason": "agent.use_ollama is false; no model comparison was run",
            "versions": {
                name: {
                    "prompt_path": path,
                    "json_valid_rate": None,
                    "sop_reference_accuracy": None,
                    "human_score": None,
                    "human_score_status": "pending manual review",
                }
                for name, path in cfg.agent.prompt_versions.items()
            },
        }

    from factory_agent.advisor import OllamaAdvisor, TemplateAdvisor
    from factory_agent.tools import FactoryTools

    raw = generate_sensor_data(cfg)
    processed, _ = preprocess_sensor_data(raw, cfg)
    data, rule, scores, fused = _fit_and_score(processed, cfg)
    scored = rule.join(fused.drop(columns="if_score"))
    incidents = sorted(
        build_incidents(data, scored, cfg),
        key=lambda item: (item.alert_type != "BREACH", -item.peak_score),
    )[: cfg.agent.prompt_eval_events]
    tools = FactoryTools(data, cfg)
    versions: dict[str, Any] = {}
    for name, prompt_path in cfg.agent.prompt_versions.items():
        agent_cfg = cfg.model_copy(
            update={"agent": cfg.agent.model_copy(update={"prompt_path": prompt_path})}
        )
        advisor = OllamaAdvisor(agent_cfg, TemplateAdvisor(agent_cfg))
        valid_json = 0
        first_attempt_valid = 0
        attempts = 0
        schema_valid = 0
        sop_refs_generated = 0
        sop_refs_valid = 0
        samples: list[dict[str, Any]] = []
        for incident in incidents:
            sops = tools.search_sop(incident.fault_hint, [incident.fault_hint])
            advice, fallback = advisor.advise(incident, sops, _advice_context(tools, incident, cfg))
            metadata = advisor.last_metadata
            valid_json += int(bool(metadata.get("json_valid")))
            first_attempt_valid += int(bool(metadata.get("first_attempt_json_valid")))
            attempts += int(metadata.get("attempts", 0))
            schema_valid += int(bool(metadata.get("schema_valid")))
            sop_refs_generated += int(metadata.get("sop_refs_generated", 0))
            sop_refs_valid += int(metadata.get("sop_refs_valid", 0))
            samples.append(
                {
                    "incident_id": incident.incident_id,
                    "fallback": fallback,
                    "advice": advice.model_dump(),
                    "human_score": None,
                }
            )
        versions[name] = {
            "prompt_path": prompt_path,
            "sample_size": len(incidents),
            "json_valid_rate": valid_json / len(incidents) if incidents else 0.0,
            "first_attempt_json_valid_rate": (
                first_attempt_valid / len(incidents) if incidents else 0.0
            ),
            "mean_attempts": attempts / len(incidents) if incidents else 0.0,
            "schema_valid_rate": schema_valid / len(incidents) if incidents else 0.0,
            "sop_reference_accuracy": (
                sop_refs_valid / sop_refs_generated if sop_refs_generated else None
            ),
            "human_score": None,
            "human_score_status": "pending manual review",
            "samples": samples,
        }
    return {"status": "completed", "versions": versions}


def _advice_context(tools: Any, incident: Any, cfg: Config) -> dict[str, Any]:
    """Collect the same causal tool context the agent passes to the advisor."""
    end_ts = str(incident.end)
    return {
        "recent_readings": tools.get_recent_readings(end_ts=end_ts, n=cfg.agent.recent_readings),
        "sensor_stats": {
            sensor: tools.get_sensor_stats(
                sensor=sensor, window=cfg.agent.stats_window, end_ts=end_ts
            )
            for sensor in SENSORS
        },
    }
