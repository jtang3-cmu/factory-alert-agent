# 結果契約與報告生成規格

> 屬於 Smart Factory Alert Agent 專案｜總覽與索引：`SPEC.md`
> 涵蓋：§12 `results.json`、§13 報告與簡報輸入
> 用途：實作 `results.py`、`report.py` 時讀這份；NotebookLM、Gamma、Canva 以這份加上 `outputs/` 為輸入。

---

## 12. 結果契約：`outputs/results.json`

所有下游（報告、簡報、NotebookLM）只讀這個檔案。欄位如下（數值為示意，實際由程式產生）：

```json
{
  "meta": {"generated_at": "ISO8601", "seed": 42, "config_hash": "sha1", "git_commit": "abc1234", "version": "1.0"},
  "data": {
    "n_rows": 500, "n_abnormal": 0, "abnormal_ratio": 0.0,
    "missing_cells": 0, "error_codes": 0, "filled_by_ffill": 0, "unfilled": 0, "unscorable": 0,
    "fault_counts": {"overheat": 0, "pressure_spike": 0, "bearing_wear": 0, "sensor_stuck": 0, "multi_drift": 0, "variance_burst": 0},
    "group_counts": {"threshold_visible": 0, "threshold_blind": 0}
  },
  "metrics": {
    "row_level": {
      "threshold": {"precision": 0, "recall": 0, "f1": 0, "fpr": 0},
      "iforest": {"precision": 0, "recall": 0, "f1": 0, "fpr": 0},
      "fused": {"precision": 0, "recall": 0, "f1": 0, "fpr": 0, "confusion": [[0, 0], [0, 0]]}
    },
    "event_level": {"events_total": 0, "events_detected": 0, "detection_rate": 0, "mean_delay_rows": 0, "max_delay_rows": 0, "tolerance_rows": 3, "false_alert_incidents_per_100_normal": 0},
    "per_fault": {"overheat": {"recall": 0, "mean_delay_rows": 0, "lead_time_median_rows": 0}},
    "per_group": {
      "threshold_visible": {"threshold": {"recall": 0}, "iforest": {"recall": 0}, "fused": {"recall": 0}},
      "threshold_blind": {"threshold": {"recall": 0}, "iforest": {"recall": 0}, "fused": {"recall": 0}}
    },
    "hint_accuracy": {"overall": 0, "confusion": {}},
    "robustness": {"seeds": [0, 19], "f1_mean": 0, "f1_std": 0},
    "ablation": [{"name": "no_rolling_features", "f1": 0}]
  },
  "incidents": [
    {"incident_id": "INC-0001", "start": "", "end": "", "n_rows": 0, "peak_score": 0, "alert_type": "BREACH", "escalated": false,
     "dominant_sensor": "temp", "affected_sensors": ["temp"], "has_hard_breach": true, "fault_hint": "overheat", "eta_minutes": null,
     "advice": {"probable_cause": "", "actions": [], "urgency": "", "sop_refs": [], "confidence": 0, "source": "template"},
     "ticket_id": "TCK-0001"}
  ],
  "agent": {"n_incidents": 0, "n_tickets": 0, "advisor_source_counts": {"template": 0, "ollama": 0}, "fallback_count": 0,
            "tool_call_counts": {}, "mean_latency_ms": 0, "prompt_versions": []},
  "stream": {"equivalent_to_batch": true, "per_row_ms_p50": 0, "per_row_ms_p95": 0, "warmup_rows": 0},
  "tests": {"total": 0, "passed": 0, "failed": 0, "skipped": 0, "coverage_percent": 0, "duration_s": 0},
  "ai_usage": {
    "entries": 0, "tools": [], "total_minutes_with_ai": 0, "total_minutes_estimated_without_ai": 0,
    "estimated_saving_ratio": 0, "by_stage": {}, "code_review": {"round1_issues": 0, "round1_fixed": 0, "round2_remaining": 0},
    "free_plan_evidence": []
  },
  "figures": {"timeseries": "outputs/figures/timeseries.png", "scores": "outputs/figures/scores.png",
              "metrics": "outputs/figures/metrics_compare.png", "confusion": "outputs/figures/confusion.png",
              "per_fault": "outputs/figures/per_fault_recall.png", "architecture": "outputs/figures/architecture.png"}
}
```

**規則**
- `results.py` 組裝時，任何必要欄位缺失就拋錯並停止（T-RPT-03）。
- `ai_usage.estimated_saving_ratio = 1 - with_ai / without_ai`，其中 `without_ai` 是**自己填寫的估計值**，報告必須標註「為自行估計」。

---

## 13. 報告與簡報輸入生成規格

### 13.1 產生的檔案

| 檔案 | 用途 | 讀取者 |
|---|---|---|
| `outputs/results.json` | 單一事實來源 | 全部下游 |
| `outputs/report.md` | 2–3 頁技術報告（Markdown） | NotebookLM、人工修訂 |
| `outputs/report.html` | 內嵌圖片的單檔 HTML | 瀏覽器列印成 PDF |
| `deliverables/report.pdf` | 繳交用 PDF | 面試官 |
| `outputs/slides_outline.md` | 以 `---` 分隔的逐頁大綱（含講稿） | Gamma / Canva / NotebookLM |
| `outputs/slides_input.json` | 結構化簡報輸入 | 簡報工具或自寫轉換 |
| `outputs/figures/*.png` | 圖表與架構圖 | 報告、簡報 |

### 13.2 渲染規則
- 使用 Jinja2 範本；範本中的所有數字都以 `{{ ... }}` 引用 `results.json`，**不得出現手寫數字**。
- 轉 PDF：優先用 `wkhtmltopdf` 或 `pandoc`；兩者都沒有時，輸出 HTML 並在 README 說明用瀏覽器列印成 PDF。
- 頁數檢查：正文 ≤ 3 頁（A4），附錄不計；超過時 `report` 指令印出警告。
- 圖表中文字用英文，避免字型缺失造成亂碼；報告正文用繁體中文。

### 13.3 報告章節（`report.md.j2`）

1. **任務描述**：目標、資料格式、題目要求對照表
2. **系統架構**：架構圖、模組分工、為何 ML 偵測加 LLM 推理
3. **資料與前處理**：資料生成設計、6 類異常（3 類門檻可見、3 類門檻盲區）、`data_quality` 數字、避免洩漏的做法
4. **模型細節**：門檻層與 ML 層的分工、IF 校準、融合與警報類型（BREACH / PATTERN）；超參數表
5. **評估結果**：三種方法對照表、混淆矩陣、各 fault_type recall、事件層級、seeds 穩健度、消融（含 threshold_visible / threshold_blind 分組；必須明說 blind 組的 threshold-only 結果為設計使然）；是否達標
6. **Agent 與 Demo**：工具、事件範例、CLI 截圖、ETA 範例、串流模式延遲與批次一致性驗證
7. **品質保證**：測試數、通過率、覆蓋率、CI
8. **AI 工具使用**：工具矩陣、各階段時間、節省估計（標註為自估）、code review 兩輪對照、2–3 個 prompt 前後對照、免費方案證明
9. **限制與上線藍圖**：模擬資料的限制（異常由自行注入、門檻盲區類別為刻意設計、異常比例高於真實）、接 MQTT/OPC-UA、與 MES 整合、edge 部署、門檻重新校準、drift 監控
10. **附錄**：config、檔案清單、重現指令

### 13.4 `slides_input.json` 結構

```json
{
  "deck": {"title": "", "subtitle": "", "language": "zh-TW", "duration_min": 15, "slide_count": 12},
  "slides": [
    {
      "id": "s05",
      "title": "評估結果：融合優於單一方法",
      "bullets": ["..."],
      "figure": "outputs/figures/metrics_compare.png",
      "speaker_notes": "...",
      "minutes": 1.5,
      "source_keys": ["metrics.row_level.fused.f1", "metrics.event_level.detection_rate"]
    }
  ]
}
```

- `bullets` 與 `speaker_notes` 中的數字由 `source_keys` 對應的欄位渲染。
- `slides_outline.md` 是同一份內容的 Markdown 版，每頁以 `---` 分隔，可整段貼進 Gamma 或 Canva。

### 13.5 15 分鐘簡報大綱（12 頁）

| # | 頁面 | 分鐘 | 資料來源 |
|---|---|---|---|
| 1 | 標題與一句話價值主張 | 0.5 | meta |
| 2 | 問題與題目對照 | 1 | SPEC.md §1 |
| 3 | 系統架構（ML 偵測 + LLM 推理） | 1.5 | architecture 圖 |
| 4 | 資料與 6 類情境式異常（門檻可見 / 盲區） | 1.5 | data.*、timeseries 圖 |
| 5 | 偵測方法（題目門檻 + IF + 融合） | 1.5 | spec-detector.md §7 |
| 6 | 評估結果與消融 | 1.5 | metrics.* |
| 7 | **Live demo**（`make demo`，逐筆即時重播） | 3 | 終端 |
| 8 | Agent 事件範例（ETA、歸因、SOP、工單） | 1 | incidents[0..2] |
| 9 | 品質保證（測試、覆蓋率、CI） | 0.5 | tests.* |
| 10 | **AI 工具工作流**（工具矩陣、時間、code review） | 2 | ai_usage.* |
| 11 | 上線藍圖與限制 | 1 | §13.3 第 9 章 |
| 12 | 總結與 Q&A | 0.5 | — |
