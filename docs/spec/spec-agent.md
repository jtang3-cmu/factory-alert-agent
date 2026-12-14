# Agent 與 CLI 規格

> 屬於 Smart Factory Alert Agent 專案｜總覽與索引：`SPEC.md`
> 涵蓋：§8 Agent、§9 CLI 與 Makefile
> 用途：實作 `tools.py`、`advisor.py`、`agent.py`、`cli.py` 時讀這份。

---

## 8. Agent 規格

### 8.1 流程
對每個 incident（BREACH 優先，其次依 `peak_score` 由高到低）：

```
1. get_recent_readings(end, n=15)      → 取最近讀值
2. get_sensor_stats(sensor, window=30) → 取統計（均值、斜率、最大值）
3. search_sop(fault_hint, keywords)    → 取 SOP 條目
4. advisor.advise(context)             → 產生建議（範本立即產生；Ollama 若 async_advice 則背景補上）
5. 若 alert_type ∈ ticket_alert_types → create_ticket(...)
6. 輸出 CLI 警報、寫入 alerts.jsonl
每一步寫入 outputs/agent_trace.jsonl（工具名稱、參數、耗時、結果摘要）
```

**串流模式**：事件開啟時立刻輸出（分數、主要感測器、ETA、範本建議）；LLM 建議完成後以 `advice_updated` 補上，不阻塞逐筆處理。

> v1 由程式決定呼叫順序（deterministic orchestration），LLM 只負責步驟 4。若時間足夠，P2 可讓 LLM 透過 tool calling 自行決定下一步；兩種模式用 `agent.mode: fixed | llm_planned` 切換，簡報時誠實說明目前實作的是哪一種。

### 8.2 工具規格

| 工具 | 輸入 | 輸出 |
|---|---|---|
| `get_recent_readings` | `end_ts: str, n: int` | 最近 n 筆讀值（list of dict） |
| `get_sensor_stats` | `sensor: str, window: int` | `{mean, std, max, slope_per_min}` |
| `search_sop` | `fault_hint: str, keywords: list[str]` | 最多 2 筆 SOP（依 fault_type 精準比對，再依關鍵字比對） |
| `create_ticket` | `incident, advice` | 寫入 `outputs/tickets.json`，回傳 ticket id |

**SOP 知識庫**（`knowledge/sop.yaml`）必須涵蓋全部 6 類 fault_type 與 `unknown`，每條含 `id`、`title`、`fault_types`、`keywords`、`checks`、`actions`、`urgency`。`variance_burst` 的 SOP 方向：檢查感測器接線與電源雜訊、機械鬆動或共振、取樣設定。SOP 內容是 AI 產生的示意資料，報告需註明。

### 8.3 建議的資料結構

```python
class Advice(BaseModel):
    alert_type: Literal["BREACH", "PATTERN"]             # 由 detector 決定，LLM 不可改
    probable_cause: str                                  # 1–2 句
    actions: list[str] = Field(min_length=1, max_length=5)
    urgency: str
    sop_refs: list[str]                                  # 必須存在於 sop.yaml，否則剔除
    confidence: float = Field(ge=0, le=1)
    source: Literal["ollama", "template"]
```

### 8.4 Advisor
- **TemplateAdvisor（預設，離線）**：以 `fault_hint` 對應 SOP 的 `checks/actions/urgency` 組成建議；`confidence` 依 fault_hint 是否為 `unknown` 與事件長度決定。
- 工具視窗、範本信心度參數與 advisor prompt 路徑由 `config.yaml` 的 `agent.recent_readings`、`agent.stats_window`、`agent.confidence_known_base`、`agent.confidence_unknown_base`、`agent.confidence_per_row`、`agent.prompt_path` 設定。
- `agent.prompt_versions` 列出 prompt 比較版本，`agent.prompt_eval_events` 設定固定比較事件數；缺少版本檔案時不得宣稱比較完成。
- 工具視窗與範本信心度參數由 `config.yaml` 的 `agent.recent_readings`、`agent.stats_window`、`agent.confidence_known_base`、`agent.confidence_unknown_base`、`agent.confidence_per_row` 設定。
- **OllamaAdvisor（`use_ollama: true`）**：
  - `POST {ollama_url}/api/chat`，要求 JSON 輸出，內容包含事件摘要、工具回傳、SOP 條目。
  - 以 `Advice` 驗證；失敗最多重試 `ollama_max_retries` 次，仍失敗或連線逾時 → 自動退回 TemplateAdvisor，並在 trace 標記 `fallback: true`。
  - Guardrails：`alert_type` 與分數強制覆蓋為 detector 的值；`sop_refs` 不在知識庫內的項目移除；`actions` 為空時退回範本。
- Prompt 放 `prompts/advisor_v{1,2,3}.md`；用同一組固定 10 個事件比較各版本的 JSON 合法率、SOP 引用正確率、人工評分，結果寫入 `results.json` 的 `agent.prompt_versions`。

### 8.5 CLI 警報格式（範例）

```
┌─ INC-0003 ─ BREACH ─ 2024-06-03 23:42 → 23:49 (8 min) ──────────┐
│ Score 0.91  | 主要感測器: vibration | 類型推測: bearing_wear      │
│ 預測: 約 6.0 分鐘後震動突破 0.07                                   │
│ 可能原因: 軸承潤滑不足或磨損，震動持續上升                         │
│ 建議: 1) 排程停機補充潤滑  2) 檢查固定螺絲  3) 追蹤 24h 趨勢       │
│ SOP: SOP-VIB-03 | 緊急程度: 當班內處理 | 工單: TCK-0002 | 來源: template │
└─────────────────────────────────────────────────────────────────────┘
```
（以上為版面範例，數值僅示意。PATTERN 警報的標題為 `PATTERN`，並多一行說明「未突破門檻，ML 偵測到異常模式」。）

---

## 9. CLI 與專案慣例

### 9.1 指令

| 指令 | 功能 | 主要輸出 |
|---|---|---|
| `generate` | 產生資料 | `data/sensor_data.csv`、`outputs/data_quality.json` |
| `detect` | 前處理 + 偵測 + Agent | `alerts.jsonl`、`tickets.json`、`agent_trace.jsonl`、終端警報 |
| `stream --speed N` | 以 `OnlineDetector` 從 baseline 之後逐筆重播，Rich live table，顯示每筆處理延遲；事件開啟即時輸出，LLM 建議非同步補上 | 終端 |
| `evaluate` | 計算指標、消融、多 seed 穩健度 | `metrics.json`、圖表 |
| `report` | 組裝 `results.json`，渲染報告與簡報輸入 | spec-report.md §13 全部檔案 |
| `run-all` | 以上依序執行（不含 pytest） | 同上 |
| `log-ai` | 新增一筆 AI 使用紀錄 | `docs/ai_usage_log.csv` |
| `chat`（P2） | 自然語言查詢事件 | 終端 |

### 9.2 Makefile 目標
`setup`、`data`、`detect`、`evaluate`、`test`、`report`、`demo`、`all`（= test → data → detect → evaluate → report）、`clean`。

> `make test` 呼叫 `scripts/run_tests.py`：跑 pytest + coverage，並把結果解析成 `outputs/test_results.json`，讓報告讀取。

### 9.3 專案慣例

見 repo 根目錄的 `AGENTS.md`。它會被 coding agent 自動讀取，所以內容刻意精簡，只放硬性規則與各 spec 檔的指路。
