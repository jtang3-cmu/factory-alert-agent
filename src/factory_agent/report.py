"""Render results-driven charts, reports, and presentation inputs."""

import base64
import json
import os
import re
import shutil
import subprocess
import warnings
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape
from markupsafe import Markup

from factory_agent.config import load_config
from factory_agent.results import build_results, validate_results


def _environment(root: Path) -> Environment:
    """Create a strict template environment rooted at the project templates."""
    return Environment(
        loader=FileSystemLoader(root / "templates"),
        autoescape=select_autoescape(enabled_extensions=()),
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )


def _result_value(results: dict[str, Any], path: str) -> Any:
    """Resolve a dotted result key with optional array indexes."""
    current: Any = results
    for part in path.split("."):
        match = re.fullmatch(r"([^[]+)(?:\[(\d+)\])?", part)
        if match is None:
            raise ValueError(f"invalid result source key: {path}")
        current = current[match.group(1)]
        if match.group(2) is not None:
            current = current[int(match.group(2))]
    return current


def validate_slides_input(
    slides_input: dict[str, Any], results: dict[str, Any], root: Path
) -> None:
    """Validate slide shape, result references, and figure files."""
    deck = slides_input.get("deck")
    slides = slides_input.get("slides")
    if not isinstance(deck, dict) or not isinstance(slides, list):
        raise ValueError("slides input must contain a deck object and slides list")
    if deck.get("slide_count") != len(slides):
        raise ValueError("slides deck count does not match slide objects")
    for slide in slides:
        required = {"id", "title", "bullets", "figure", "speaker_notes", "minutes", "source_keys"}
        missing = required.difference(slide)
        if missing:
            raise ValueError(f"slide {slide.get('id', '<unknown>')} is missing {sorted(missing)}")
        for key in slide["source_keys"]:
            try:
                _result_value(results, key)
            except (KeyError, IndexError, TypeError) as error:
                raise ValueError(f"slide source key is unavailable: {key}") from error
        figure_path = Path(slide["figure"])
        if not (figure_path if figure_path.is_absolute() else root / figure_path).is_file():
            raise ValueError(f"slide figure is missing: {figure_path}")


def build_slides_input(results: dict[str, Any], root: Path) -> dict[str, Any]:
    """Build validated slide JSON using values exclusively from results."""
    validate_results(results)
    row = results["metrics"]["row_level"]
    event = results["metrics"]["event_level"]
    groups = results["metrics"]["per_group"]
    tool_names = ", ".join(results["ai_usage"]["tools"]) or "未記錄"
    prompt_status = results["agent"]["prompt_versions"].get("status", "unknown")
    slide_minutes = results["presentation"]["slide_minutes"]
    figures = results["figures"]
    slides = [
        {
            "id": "s01",
            "title": "Smart Factory Alert Agent",
            "bullets": ["設備感測異常偵測、事件彙整與建議流程"],
            "figure": figures["architecture"],
            "speaker_notes": "介紹專案目標與偵測、建議的責任分工。",
            "minutes": slide_minutes[0],
            "source_keys": ["meta.seed", "meta.version"],
        },
        {
            "id": "s02",
            "title": "資料與前處理",
            "bullets": [
                f"資料列數：{results['data']['n_rows']}",
                f"異常列：{results['data']['n_abnormal']}",
                f"未評分列：{results['data']['unscorable']}",
            ],
            "figure": figures["timeseries"],
            "speaker_notes": "資料由固定 seed 產生；前處理只使用當下與過去資料。",
            "minutes": slide_minutes[1],
            "source_keys": ["data.n_rows", "data.n_abnormal", "data.unscorable"],
        },
        {
            "id": "s03",
            "title": "偵測與 Agent 架構",
            "bullets": ["題目門檻與 Isolation Forest 融合", "固定流程工具呼叫與 SOP 建議"],
            "figure": figures["architecture"],
            "speaker_notes": "門檻負責已知越界；Isolation Forest 補充整體模式偵測。",
            "minutes": slide_minutes[2],
            "source_keys": ["model.n_estimators", "model.alert_threshold"],
        },
        {
            "id": "s04",
            "title": "六類異常設計",
            "bullets": [
                f"門檻可見列數：{results['data']['group_counts']['threshold_visible']}",
                f"門檻盲區列數：{results['data']['group_counts']['threshold_blind']}",
            ],
            "figure": figures["timeseries"],
            "speaker_notes": "盲區類別刻意維持在題目門檻內，檢驗 ML 的補充能力。",
            "minutes": slide_minutes[3],
            "source_keys": [
                "data.group_counts.threshold_visible",
                "data.group_counts.threshold_blind",
            ],
        },
        {
            "id": "s05",
            "title": "偵測方法比較",
            "bullets": [
                f"Threshold F1：{row['threshold']['f1']:.3f}",
                f"IF F1：{row['iforest']['f1']:.3f}",
                f"Fused F1：{row['fused']['f1']:.3f}",
            ],
            "figure": figures["metrics"],
            "speaker_notes": "列層級表現需與事件偵測率和誤報成本一起判讀。",
            "minutes": slide_minutes[4],
            "source_keys": [
                "metrics.row_level.threshold.f1",
                "metrics.row_level.iforest.f1",
                "metrics.row_level.fused.f1",
            ],
        },
        {
            "id": "s06",
            "title": "事件層級與消融",
            "bullets": [
                f"事件偵測率：{event['detection_rate']:.3f}",
                f"門檻盲區 recall：{groups['threshold_blind']['fused']['recall']:.3f}",
                f"誤報事件率：{event['false_alert_incidents_per_100_normal']:.3f} / 100 正常列",
            ],
            "figure": figures["per_fault"],
            "speaker_notes": "比較消融結果，說明 rolling 特徵和 hard-breach floor 的作用。",
            "minutes": slide_minutes[5],
            "source_keys": [
                "metrics.event_level.detection_rate",
                "metrics.per_group.threshold_blind.fused.recall",
                "metrics.event_level.false_alert_incidents_per_100_normal",
            ],
        },
        {
            "id": "s07",
            "title": "Live demo",
            "bullets": ["使用 make demo 逐列重播感測資料"],
            "figure": figures["scores"],
            "speaker_notes": "示範事件開啟、建議產生與 stream/batch 一致性。",
            "minutes": slide_minutes[6],
            "source_keys": ["stream.equivalent_to_batch", "stream.per_row_ms_p95"],
        },
        {
            "id": "s08",
            "title": "Incident 建議與工單",
            "bullets": [
                f"事件數：{results['agent']['n_incidents']}",
                f"工單數：{results['agent']['n_tickets']}",
                f"Advisor prompt 狀態：{prompt_status}",
            ],
            "figure": figures["scores"],
            "speaker_notes": "展示事件歸因、SOP、ETA 與 ticket 輸出。",
            "minutes": slide_minutes[7],
            "source_keys": ["agent.n_incidents", "agent.n_tickets"],
        },
        {
            "id": "s09",
            "title": "品質保證",
            "bullets": [
                f"通過測試：{results['tests']['passed']}",
                f"覆蓋率：{results['tests']['coverage_percent']:.2f}%",
                f"批次與串流一致：{results['stream']['equivalent_to_batch']}",
            ],
            "figure": figures["confusion"],
            "speaker_notes": "列出測試、覆蓋率與批次/串流驗證狀況。",
            "minutes": slide_minutes[8],
            "source_keys": ["tests.passed", "tests.coverage_percent", "stream.equivalent_to_batch"],
        },
        {
            "id": "s10",
            "title": "AI 工具工作流",
            "bullets": [f"工具：{tool_names}", f"Prompt 比較狀態：{prompt_status}"],
            "figure": figures["architecture"],
            "speaker_notes": "AI 工具使用時間如未記錄，明確說明資料缺口，不估填。",
            "minutes": slide_minutes[9],
            "source_keys": ["ai_usage.entries", "ai_usage.total_minutes_with_ai"],
        },
        {
            "id": "s11",
            "title": "限制與上線藍圖",
            "bullets": ["模擬資料需以現場資料重新校準", "透過 MQTT/OPC-UA 串接設備資料"],
            "figure": figures["architecture"],
            "speaker_notes": "說明合成資料的限制與上線所需的驗證工作。",
            "minutes": slide_minutes[10],
            "source_keys": ["data.n_rows", "stream.per_row_ms_p95"],
        },
        {
            "id": "s12",
            "title": "總結與 Q&A",
            "bullets": ["融合偵測、事件管理、工具建議與可重現評估"],
            "figure": figures["metrics"],
            "speaker_notes": "回顧核心發現並回答問題。",
            "minutes": slide_minutes[11],
            "source_keys": ["metrics.row_level.fused.f1"],
        },
    ]
    slides_input = {
        "deck": {
            "title": "Smart Factory Alert Agent",
            "subtitle": "感測異常偵測、事件彙整與維護建議",
            "language": results["presentation"]["language"],
            "duration_min": results["presentation"]["duration_min"],
            "slide_count": len(slides),
        },
        "slides": slides,
    }
    validate_slides_input(slides_input, results, root)
    return slides_input


def render_figures(results_path: str | Path) -> list[Path]:
    """Render all report figures using only numeric data embedded in results.json."""
    path = Path(results_path)
    matplotlib_config = path.parent / ".matplotlib"
    matplotlib_config.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("MPLCONFIGDIR", str(matplotlib_config))
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

    results = json.loads(path.read_text(encoding="utf-8"))
    validate_results(results)
    figure_dir = path.parent / "figures"
    figure_dir.mkdir(parents=True, exist_ok=True)
    outputs: list[Path] = []
    figure_paths = results["figures"]

    figure, axes = plt.subplots(
        len(results["figure_data"]["timeseries"]["sensors"]), 1, sharex=True
    )
    timeline = results["figure_data"]["timeseries"]
    for axis, (sensor, values) in zip(axes, timeline["sensors"].items(), strict=True):
        valid = [(index, value) for index, value in enumerate(values) if value is not None]
        axis.plot([item[0] for item in valid], [item[1] for item in valid], linewidth=0.8)
        abnormal = [
            index
            for index, value in enumerate(timeline["abnormal"])
            if value and values[index] is not None
        ]
        axis.scatter(
            abnormal,
            [values[index] for index in abnormal],
            s=5,
            color="crimson",
        )
        axis.set_ylabel(sensor)
        axis.grid(alpha=0.2)
    axes[-1].set_xlabel("Row index")
    figure.suptitle("Sensor readings and labeled abnormal rows")
    figure.tight_layout()
    target = figure_dir / Path(figure_paths["timeseries"]).name
    figure.savefig(target)
    plt.close(figure)
    outputs.append(target)

    scores = results["figure_data"]["scores"]
    figure, axis = plt.subplots()
    for name in ("rule_score", "if_score", "fused_score"):
        values = scores[name]
        valid = [(index, value) for index, value in enumerate(values) if value is not None]
        axis.plot([item[0] for item in valid], [item[1] for item in valid], label=name)
    axis.set_xlabel("Row index")
    axis.set_ylabel("Score")
    axis.legend()
    axis.grid(alpha=0.2)
    figure.tight_layout()
    target = figure_dir / Path(figure_paths["scores"]).name
    figure.savefig(target)
    plt.close(figure)
    outputs.append(target)

    methods = ("threshold", "iforest", "fused")
    metrics = ("precision", "recall", "f1", "fpr")
    figure, axis = plt.subplots()
    width = 0.2
    x_positions = np.arange(len(metrics))
    for index, method in enumerate(methods):
        axis.bar(
            x_positions + index * width,
            [results["metrics"]["row_level"][method][metric] for metric in metrics],
            width,
            label=method,
        )
    axis.set_xticks(x_positions + width, metrics)
    axis.set_ylim(0, 1)
    axis.legend()
    axis.set_title("Row-level method comparison")
    figure.tight_layout()
    target = figure_dir / Path(figure_paths["metrics"]).name
    figure.savefig(target)
    plt.close(figure)
    outputs.append(target)

    confusion = results["metrics"]["row_level"]["fused"]["confusion"]
    figure, axis = plt.subplots()
    axis.imshow(confusion, cmap="Blues")
    axis.set_xticks((0, 1), ("Normal", "Abnormal"))
    axis.set_yticks((0, 1), ("Normal", "Abnormal"))
    axis.set_xlabel("Predicted")
    axis.set_ylabel("Actual")
    for row_index, row in enumerate(confusion):
        for column_index, value in enumerate(row):
            axis.text(column_index, row_index, str(value), ha="center", va="center")
    figure.tight_layout()
    target = figure_dir / Path(figure_paths["confusion"]).name
    figure.savefig(target)
    plt.close(figure)
    outputs.append(target)

    fault_metrics = results["metrics"]["per_fault"]
    figure, axis = plt.subplots()
    fault_names = list(fault_metrics)
    axis.bar(fault_names, [fault_metrics[name]["recall"] for name in fault_names])
    axis.set_ylim(0, 1)
    axis.set_ylabel("Recall")
    axis.tick_params(axis="x", labelrotation=35)
    figure.tight_layout()
    target = figure_dir / Path(figure_paths["per_fault"]).name
    figure.savefig(target)
    plt.close(figure)
    outputs.append(target)

    figure, axis = plt.subplots(figsize=(9, 4))
    axis.set_xlim(0, 1)
    axis.set_ylim(0, 1)
    axis.axis("off")
    nodes = {
        "Input data": (0.08, 0.66),
        "Causal preprocessing": (0.34, 0.66),
        "Threshold + Isolation Forest": (0.62, 0.66),
        "Incident + Agent tools": (0.62, 0.28),
        "Alerts / tickets / reports": (0.84, 0.48),
    }
    for label, (x_coord, y_coord) in nodes.items():
        axis.add_patch(
            FancyBboxPatch(
                (x_coord, y_coord),
                0.16,
                0.16,
                boxstyle="round,pad=0.02",
                facecolor="#e9f2fb",
                edgecolor="#315a7d",
            )
        )
        axis.text(x_coord + 0.08, y_coord + 0.08, label, ha="center", va="center", fontsize=8)
    edges = (
        ((0.24, 0.74), (0.34, 0.74)),
        ((0.50, 0.74), (0.62, 0.74)),
        ((0.70, 0.66), (0.70, 0.44)),
        ((0.78, 0.74), (0.88, 0.64)),
        ((0.78, 0.36), (0.88, 0.48)),
    )
    for start, end in edges:
        axis.add_patch(FancyArrowPatch(start, end, arrowstyle="->", mutation_scale=10))
    figure.tight_layout()
    target = figure_dir / Path(figure_paths["architecture"]).name
    figure.savefig(target)
    plt.close(figure)
    outputs.append(target)
    return outputs


def generate_demo_gif(results_path: str | Path, output_path: str | Path) -> Path:
    """Create a short animated terminal-style preview from results.json values."""
    from PIL import Image, ImageDraw, ImageFont

    results = json.loads(Path(results_path).read_text(encoding="utf-8"))
    validate_results(results)
    font = ImageFont.load_default()
    first = results["incidents"][0] if results["incidents"] else None
    title = "Smart Factory Alert Agent"
    lines = [
        [title, "Loading generated sensor data..."],
        [title, "Scoring with threshold rules and Isolation Forest..."],
        [
            title,
            (
                f"{first['alert_type']} {first['incident_id']} score={first['peak_score']:.3f}"
                if first
                else "No incidents detected"
            ),
        ],
        [
            title,
            f"Fused F1={results['metrics']['row_level']['fused']['f1']:.3f}",
            f"Stream/batch match={results['stream']['equivalent_to_batch']}",
        ],
    ]
    frames = []
    for frame_lines in lines:
        frame = Image.new("RGB", (900, 240), "#111827")
        draw = ImageDraw.Draw(frame)
        for index, line in enumerate(frame_lines):
            draw.text(
                (28, 36 + index * 42),
                line,
                font=font,
                fill="#d1fae5" if index else "#93c5fd",
            )
        frames.append(frame)
    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    frames[0].save(target, save_all=True, append_images=frames[1:], duration=900, loop=0)
    return target


def render_report(config_path: str | Path = "config.yaml") -> dict[str, Any]:
    """Build results, render report/slides, figures, HTML, and optional PDF."""
    config_file = Path(config_path).resolve()
    root = config_file.parent
    config = load_config(config_file)
    output_dir = Path(config.paths.outputs)
    if not output_dir.is_absolute():
        output_dir = root / output_dir
    results = build_results(config_file)
    results_path = output_dir / "results.json"
    render_figures(results_path)
    environment = _environment(root)
    figure_links: dict[str, str] = {}
    for name, figure_path in results["figures"].items():
        absolute = Path(figure_path)
        if not absolute.is_absolute():
            absolute = root / absolute
        figure_links[name] = Path(os.path.relpath(absolute, output_dir)).as_posix()
    report_markdown = environment.get_template("report.md.j2").render(
        results=results, figure_links=figure_links
    )
    markdown_path = output_dir / "report.md"
    markdown_path.write_text(report_markdown, encoding="utf-8")

    pandoc = shutil.which("pandoc")
    if pandoc is None:
        raise RuntimeError("pandoc is required to render report.html and slides_outline.md")
    conversion = subprocess.run(
        [pandoc, str(markdown_path), "--from", "markdown", "--to", "html5"],
        cwd=root,
        capture_output=True,
        check=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    html_body = conversion.stdout
    for figure_path in results["figures"].values():
        image_path = Path(figure_path)
        if not image_path.is_absolute():
            image_path = root / image_path
        relative_path = Path(image_path).relative_to(output_dir)
        encoded = base64.b64encode(image_path.read_bytes()).decode("ascii")
        html_body = html_body.replace(
            f'src="{relative_path.as_posix()}"', f'src="data:image/png;base64,{encoded}"'
        )
    html = environment.get_template("report.html.j2").render(body=Markup(html_body))
    (output_dir / "report.html").write_text(html, encoding="utf-8")

    slides = build_slides_input(results, root)
    (output_dir / "slides_input.json").write_text(
        json.dumps(slides, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    outline_slides = []
    for slide in slides["slides"]:
        figure_path = Path(slide["figure"])
        if not figure_path.is_absolute():
            figure_path = root / figure_path
        outline_slides.append(
            {**slide, "figure_link": Path(os.path.relpath(figure_path, output_dir)).as_posix()}
        )
    outline = environment.get_template("slides_outline.md.j2").render(slides=outline_slides)
    (output_dir / "slides_outline.md").write_text(outline, encoding="utf-8")

    gif_path = generate_demo_gif(results_path, root / "docs" / "assets" / "demo.gif")
    pdf_path = root / "deliverables" / "report.pdf"
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    pdf_generated = False
    pdf_command = [
        pandoc,
        str(markdown_path),
        f"--resource-path={output_dir}",
        "--variable=geometry:a4paper,margin=0.55in",
        "--variable=fontsize=9pt",
        "--output",
        str(pdf_path),
    ]
    xelatex = shutil.which("xelatex")
    if xelatex is not None:
        pdf_command.extend(
            [
                "--pdf-engine=xelatex",
                "-V",
                "mainfont=Microsoft JhengHei",
                "-V",
                "CJKmainfont=Microsoft JhengHei",
            ]
        )
    try:
        subprocess.run(
            pdf_command,
            cwd=root,
            capture_output=True,
            check=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        pdf_generated = pdf_path.is_file()
    except (OSError, subprocess.CalledProcessError) as error:
        if pdf_path.exists():
            pdf_path.unlink()
        warnings.warn(
            f"PDF could not be rendered ({error}); "
            "use outputs/report.html and print it from a browser.",
            stacklevel=2,
        )
    if pdf_generated:
        pdfinfo = shutil.which("pdfinfo")
        if pdfinfo is not None:
            try:
                info = subprocess.run(
                    [pdfinfo, str(pdf_path)],
                    capture_output=True,
                    check=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                ).stdout
                page_match = re.search(r"(?m)^Pages:\s+(\d+)\s*$", info or "")
                if (
                    page_match
                    and int(page_match.group(1)) > results["report_constraints"]["max_pages"]
                ):
                    warnings.warn(
                        "The rendered report exceeds the configured page limit.", stacklevel=2
                    )
            except (OSError, subprocess.CalledProcessError):
                warnings.warn(
                    "PDF page count could not be checked in this environment.", stacklevel=2
                )
    return {
        "results": results,
        "markdown": markdown_path,
        "html": output_dir / "report.html",
        "slides": output_dir / "slides_input.json",
        "outline": output_dir / "slides_outline.md",
        "gif": gif_path,
        "pdf": pdf_path if pdf_generated else None,
    }
