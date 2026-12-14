"""Command-line entry points for detection and basic evaluation."""

import argparse
import concurrent.futures
import json
import re
import time
import unicodedata
from collections.abc import Callable, Sequence
from pathlib import Path

import numpy as np
import pandas as pd
from rich.console import Console
from rich.live import Live
from rich.table import Table

from factory_agent.advisor import Advice, OllamaAdvisor, TemplateAdvisor, build_advisor
from factory_agent.agent import FactoryAgent, submit_async_advice
from factory_agent.config import Config, load_config
from factory_agent.detector import (
    FEATURE_COLUMNS,
    fit_iforest,
    fuse,
    iforest_scores,
    save_iforest,
    threshold_check,
)
from factory_agent.evaluate import (
    evaluate_ablations,
    evaluate_methods,
    evaluate_prompt_versions,
    evaluate_robustness,
    tune_alert_threshold,
)
from factory_agent.incidents import Incident, build_incidents
from factory_agent.online import OnlineDetector
from factory_agent.preprocess import preprocess_sensor_data
from factory_agent.report import render_report
from factory_agent.tools import FactoryTools


def _data_and_features(cfg: Config) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Load configured data and calculate causal features and rule scores."""
    source = Path(cfg.data.csv_path)
    if not source.exists():
        raise FileNotFoundError(f"sensor data not found: {source}; run the data command first")
    raw = pd.read_csv(source)
    processed, _ = preprocess_sensor_data(raw, cfg)
    threshold = threshold_check(processed, cfg)
    return raw, processed, threshold


def _baseline_mask(processed: pd.DataFrame, cfg: Config) -> pd.Series:
    """Select scorable baseline rows for model fitting."""
    baseline = pd.Series(processed.index < cfg.data.baseline_rows, index=processed.index)
    return baseline & ~processed["unscorable"].astype(bool)


def _run_detection(cfg: Config) -> list[Incident]:
    """Run the configured detector and write row and incident outputs."""
    _, processed, threshold = _data_and_features(cfg)
    baseline = processed.loc[_baseline_mask(processed, cfg), list(FEATURE_COLUMNS)]
    model = fit_iforest(baseline, cfg)
    scoring_data = processed.copy()
    scoring_data.loc[scoring_data.index < cfg.data.baseline_rows, "unscorable"] = True
    threshold = threshold_check(scoring_data, cfg)
    if_scores = iforest_scores(model, scoring_data)
    fused = fuse(threshold, if_scores, cfg)
    scored = threshold.join(fused.drop(columns="if_score"))
    incidents = build_incidents(scoring_data, scored, cfg)

    incident_ids = pd.Series(None, index=processed.index, dtype=object)
    for incident in incidents:
        in_range = scoring_data["timestamp"].between(incident.start, incident.end)
        incident_ids.loc[in_range] = incident.incident_id
    output_columns = [
        "timestamp",
        "breach_temp",
        "breach_pressure",
        "breach_vibration",
        "rule_score",
        "if_score",
        "fused",
        "fused_score",
        "is_alert",
        "alert_type",
        "escalated",
        "incident_id",
    ]
    row_output = scored.join(if_scores).copy()
    row_output["fused"] = row_output["fused_score"]
    row_output["incident_id"] = incident_ids
    output_dir = Path(cfg.paths.outputs)
    output_dir.mkdir(parents=True, exist_ok=True)
    row_output.insert(0, "timestamp", scoring_data["timestamp"])
    row_output.loc[:, output_columns].to_csv(output_dir / "detections.csv", index=False)
    (output_dir / "incidents.json").write_text(
        json.dumps([incident.to_dict() for incident in incidents], indent=2, default=str),
        encoding="utf-8",
    )
    save_iforest(model, output_dir / "iforest_model.joblib")
    alerts = FactoryAgent(scoring_data, incidents, cfg).run()
    _print_alerts(alerts, cfg)
    return incidents


SENSOR_LABELS: dict[str, str] = {"temp": "溫度", "pressure": "壓力", "vibration": "震動"}
PATTERN_NOTE = "說明: 未突破門檻，ML 偵測到異常模式"


def _display_width(text: str) -> int:
    """Return terminal cell width, counting East Asian wide characters as two."""
    return sum(2 if unicodedata.east_asian_width(char) in {"W", "F"} else 1 for char in text)


def _format_time_range(start: object, end: object, n_rows: int, cfg: Config) -> str:
    """Format an incident time span with its duration in minutes."""
    start_ts = pd.Timestamp(str(start))
    end_ts = pd.Timestamp(str(end))
    end_format = "%H:%M" if start_ts.date() == end_ts.date() else "%Y-%m-%d %H:%M"
    duration = n_rows * cfg.data.interval_minutes
    return f"{start_ts:%Y-%m-%d %H:%M} → {end_ts.strftime(end_format)} ({duration:g} min)"


def _format_eta(incident: dict[str, object], cfg: Config) -> str:
    """Describe the predicted threshold breach for an incident."""
    eta = incident.get("eta_minutes")
    sensor = incident.get("dominant_sensor")
    if isinstance(eta, int | float) and isinstance(sensor, str):
        threshold = cfg.abnormal_threshold[f"{sensor}_high"]
        label = SENSOR_LABELS.get(sensor, sensor)
        return f"預測: 約 {eta:.1f} 分鐘後{label}突破 {threshold:g}"
    if incident.get("has_hard_breach"):
        return "預測: 已突破題目門檻"
    return "預測: 無上升趨勢，暫無 ETA"


def _as_list(value: object) -> list[object]:
    """Return list-like advice fields as a list and anything else as empty."""
    return list(value) if isinstance(value, list | tuple) else []


def format_alert(
    incident: dict[str, object],
    advice: dict[str, object],
    ticket_id: object,
    cfg: Config,
) -> str:
    """Render one incident as the boxed terminal alert defined in spec-agent §8.5."""
    n_rows = int(str(incident["n_rows"]))
    header = (
        f"─ {incident['incident_id']} ─ {incident['alert_type']} ─ "
        f"{_format_time_range(incident['start'], incident['end'], n_rows, cfg)} "
    )
    actions = _as_list(advice.get("actions"))
    action_text = "  ".join(f"{index}) {action}" for index, action in enumerate(actions, start=1))
    sop_refs = _as_list(advice.get("sop_refs"))
    lines = [
        f"Score {float(str(incident['peak_score'])):.2f}  | "
        f"主要感測器: {incident['dominant_sensor'] or 'none'} | "
        f"類型推測: {incident['fault_hint']}",
        _format_eta(incident, cfg),
    ]
    if incident["alert_type"] == "PATTERN":
        lines.append(PATTERN_NOTE)
    lines += [
        f"可能原因: {advice['probable_cause']}",
        f"建議: {action_text}",
        f"SOP: {', '.join(str(ref) for ref in sop_refs) or 'none'} | "
        f"緊急程度: {advice['urgency']} | 工單: {ticket_id or 'none'} | "
        f"來源: {advice['source']}",
    ]
    inner = max(_display_width(header), *(_display_width(line) + 2 for line in lines))
    top = f"┌{header}{'─' * (inner - _display_width(header))}┐"
    body = [f"│ {line}{' ' * (inner - _display_width(line) - 2)} │" for line in lines]
    bottom = f"└{'─' * inner}┘"
    return "\n".join([top, *body, bottom])


def _print_alerts(alerts: list[dict[str, object]], cfg: Config) -> None:
    """Print boxed terminal alerts with detector-owned type and advice."""
    for alert in alerts:
        incident = alert["incident"]
        advice = alert["advice"]
        if not isinstance(incident, dict) or not isinstance(advice, dict):
            continue
        print(format_alert(incident, advice, alert["ticket_id"], cfg))


def _drain_advice(
    pending: list[tuple[str, concurrent.futures.Future[tuple[Advice, bool]]]],
    events: list[dict[str, object]],
    wait: bool,
    emit: Callable[[str], None] = print,
) -> None:
    """Emit advice_updated for finished model advice; optionally wait for the rest."""
    remaining: list[tuple[str, concurrent.futures.Future[tuple[Advice, bool]]]] = []
    for incident_id, future in pending:
        if not wait and not future.done():
            remaining.append((incident_id, future))
            continue
        advice, fallback = future.result()
        events.append(
            {
                "event": "advice_updated",
                "incident_id": incident_id,
                "advice": advice.model_dump(),
                "fallback": fallback,
            }
        )
        emit(f"advice_updated {incident_id} source={advice.source} fallback={fallback}")
    pending[:] = remaining


def build_stream_table(status: dict[str, object]) -> Table:
    """Render the live stream status, including per-row processing latency."""
    table = Table(title="Stream replay (OnlineDetector)", show_header=True)
    table.add_column("項目")
    table.add_column("值", justify="right")
    for key, value in status.items():
        table.add_row(key, str(value))
    return table


def _stream_status(
    position: int,
    total: int,
    row: pd.Series,
    scored: dict[str, object],
    latencies: list[float],
    open_incident: str | None,
    opened: int,
) -> dict[str, object]:
    """Summarize the latest replayed row for the live table."""
    score = scored.get("fused_score")
    return {
        "進度": f"{position}/{total}",
        "時間": str(row.get("timestamp", "")),
        "分數": f"{score:.3f}" if isinstance(score, float) else "未評分",
        "警報": str(scored.get("alert_type") or "—") if scored.get("is_alert") else "—",
        "本筆延遲 (ms)": f"{latencies[-1]:.2f}",
        "目前 p95 (ms)": f"{float(np.percentile(latencies, 95)):.2f}",
        "進行中事件": open_incident or "—",
        "已開啟事件數": opened,
    }


def _run_stream(cfg: Config, speed: float) -> dict[str, float]:
    """Replay post-baseline preprocessed rows through the frozen online detector."""
    if speed < 0:
        raise ValueError("stream speed must be non-negative")
    _, processed, _ = _data_and_features(cfg)
    baseline = processed.loc[_baseline_mask(processed, cfg), list(FEATURE_COLUMNS)]
    model = fit_iforest(baseline, cfg)
    online = OnlineDetector(model, cfg)
    template = TemplateAdvisor(cfg)
    advisor = build_advisor(cfg)
    tools = FactoryTools(processed, cfg)
    events: list[dict[str, object]] = []
    pending: list[tuple[str, concurrent.futures.Future[tuple[Advice, bool]]]] = []
    latencies: list[float] = []
    output_dir = Path(cfg.paths.outputs)
    output_dir.mkdir(parents=True, exist_ok=True)
    console = Console()

    def emit(text: str) -> None:
        console.print(text, markup=False, highlight=False, soft_wrap=True)

    replay = processed.iloc[cfg.data.baseline_rows :]
    open_incident: str | None = None
    opened = 0
    with (
        concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor,
        Live(console=console, auto_refresh=False, transient=False) as live,
    ):
        for position, (_, row) in enumerate(replay.iterrows(), start=1):
            started = time.perf_counter()
            row_events = online.update({str(key): value for key, value in row.to_dict().items()})
            latencies.append((time.perf_counter() - started) * 1000)
            for event in row_events:
                if event["event"] == "incident_opened":
                    open_incident = str(event["incident"].incident_id)
                    opened += 1
                elif event["event"] == "incident_closed":
                    open_incident = None
            for event in row_events:
                if event["event"] == "scored":
                    continue
                incident = event["incident"]
                if not isinstance(incident, Incident):
                    continue
                record: dict[str, object] = {
                    "event": event["event"],
                    "incident": incident.to_dict(),
                }
                advice_update: dict[str, object] | None = None
                if event["event"] == "incident_opened":
                    sops = tools.search_sop(incident.fault_hint, [incident.fault_hint])
                    advice = template.advise(incident, sops)
                    record["advice"] = advice.model_dump()
                    if isinstance(advisor, OllamaAdvisor) and cfg.agent.async_advice:
                        context = {
                            "recent_readings": tools.get_recent_readings(
                                str(incident.end), cfg.agent.recent_readings
                            )
                        }
                        future = submit_async_advice(executor, advisor, incident, sops, context)
                        pending.append((incident.incident_id, future))
                    elif isinstance(advisor, OllamaAdvisor):
                        final_advice, fallback = advisor.advise(
                            incident,
                            sops,
                            {
                                "recent_readings": tools.get_recent_readings(
                                    str(incident.end), cfg.agent.recent_readings
                                )
                            },
                        )
                        advice_update = {
                            "event": "advice_updated",
                            "incident_id": incident.incident_id,
                            "advice": final_advice.model_dump(),
                            "fallback": fallback,
                        }
                    emit(format_alert(incident.to_dict(), advice.model_dump(), None, cfg))
                events.append(record)
                if advice_update is not None:
                    events.append(advice_update)
            _drain_advice(pending, events, wait=False, emit=emit)
            status = _stream_status(
                position, len(replay), row, row_events[0], latencies, open_incident, opened
            )
            live.update(build_stream_table(status), refresh=True)
            if speed > 0:
                time.sleep(cfg.data.interval_minutes * 60 / speed)
        events.extend(
            {"event": "incident_closed", "incident": event["incident"].to_dict()}
            for event in online.close()
        )
        _drain_advice(pending, events, wait=True, emit=emit)
    (output_dir / "stream_events.jsonl").write_text(
        "".join(json.dumps(event, ensure_ascii=False, default=str) + "\n" for event in events),
        encoding="utf-8",
    )
    latency_stats = {
        "p50_ms": float(pd.Series(latencies).quantile(0.50)) if latencies else 0.0,
        "p95_ms": float(pd.Series(latencies).quantile(0.95)) if latencies else 0.0,
        "rows": float(len(latencies)),
    }
    (output_dir / "stream_latency.json").write_text(
        json.dumps(latency_stats, indent=2), encoding="utf-8"
    )
    if not console.is_terminal:
        console.line()
    emit(f"Stream replay completed: {len(latencies)} rows, p95={latency_stats['p95_ms']:.3f} ms")
    return latency_stats


def _persist_alert_threshold(config_path: str | Path, threshold: float) -> None:
    """Update the configured alert threshold while preserving YAML comments."""
    path = Path(config_path)
    content = path.read_text(encoding="utf-8")
    replacement = f"  alert_threshold: {threshold:.12g}"
    updated, replacements = re.subn(r"(?m)^  alert_threshold:\s*.*$", replacement, content, count=1)
    if replacements != 1:
        raise ValueError("could not find detector.alert_threshold in config.yaml")
    path.write_text(updated, encoding="utf-8")


def _run_evaluation(config_path: str | Path) -> dict[str, object]:
    """Tune on development seeds, evaluate seed 42, and save method metrics."""
    cfg = load_config(config_path)
    selected_threshold, tuning = tune_alert_threshold(cfg)
    _persist_alert_threshold(config_path, selected_threshold)
    cfg = load_config(config_path)
    _, processed, threshold = _data_and_features(cfg)
    baseline = processed.loc[_baseline_mask(processed, cfg), list(FEATURE_COLUMNS)]
    model = fit_iforest(baseline, cfg)
    scoring_data = processed.copy()
    scoring_data.loc[scoring_data.index < cfg.data.baseline_rows, "unscorable"] = True
    threshold = threshold_check(scoring_data, cfg)
    if_scores = iforest_scores(model, scoring_data)
    fused = fuse(threshold, if_scores, cfg)
    metrics = evaluate_methods(scoring_data, threshold, if_scores, fused, cfg)
    metrics["alert_threshold"] = selected_threshold
    metrics["development_tuning"] = tuning
    metrics["robustness"] = evaluate_robustness(cfg)
    metrics["ablation"] = evaluate_ablations(cfg)
    metrics["prompt_versions"] = evaluate_prompt_versions(cfg)
    output_dir = Path(cfg.paths.outputs)
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "evaluation.json").write_text(
        json.dumps(metrics, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    for method in ("threshold_only", "if_only", "fused"):
        result = metrics[method]
        row = result["row"]
        event = result["event"]
        print(
            f"{method:14} precision={row['precision']:.3f} recall={row['recall']:.3f} "
            f"f1={row['f1']:.3f} event_recall={event['detection_rate']:.3f} "
            f"false_incidents/100={event['false_incidents_per_100_normal_rows']:.3f}"
        )
    print(f"Selected alert_threshold={selected_threshold:.6g} using seeds 100-109")
    return metrics


def main(argv: Sequence[str] | None = None) -> int:
    """Run a project CLI command."""
    parser = argparse.ArgumentParser(prog="factory-alert")
    parser.add_argument("command", choices=("detect", "evaluate", "stream", "report"))
    parser.add_argument("--config", default="config.yaml")
    parser.add_argument("--speed", type=float, default=0.0)
    arguments = parser.parse_args(argv)
    cfg = load_config(arguments.config)
    if arguments.command == "detect":
        incidents = _run_detection(cfg)
        print(f"Wrote {len(incidents)} incidents to {cfg.paths.outputs}")
        return 0
    if arguments.command == "stream":
        _run_stream(cfg, arguments.speed)
        return 0
    if arguments.command == "report":
        artifacts = render_report(arguments.config)
        print(f"Wrote report artifacts to {cfg.paths.outputs}")
        if artifacts["pdf"] is None:
            print("PDF unavailable; print outputs/report.html from a browser.")
        return 0
    _run_evaluation(arguments.config)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
