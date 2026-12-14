# Project Spec：Smart Factory Alert Agent（智慧工廠設備異常告警 Agent）

> 版本 1.2（見 `CHANGES.md`）｜對應作業：和碩 ML Engineer take-home，Assignment 3
> 本文件是總覽與索引；詳細規格分在 `docs/spec/` 的各檔案，互相以「檔名 §章節」引用，章節編號全專案唯一。所有 AI 工具都從這些 spec 取得需求；程式、測試、報告、簡報的數字一律來自程式輸出的 `outputs/results.json`，不手寫。

---

## 0. 如何使用這份 spec

### 0.1 設計原則
1. **只用免費工具。**程式執行環境全部開源或本機執行；AI 輔助工具只列免費方案（見 spec-ai-usage.md §15 允許清單）。
2. **結果驅動報告。**pipeline 跑完後產生 `outputs/results.json`，報告與簡報輸入檔都由它渲染，數字不會與實際結果不一致。
3. **偵測交給 ML，推理交給 LLM。**LLM 不判斷數值是否異常，也不能改警報類型（BREACH / PATTERN）與分數。
4. **一個指令重現全部。**`make all` 從測試、資料、偵測、評估到報告全部跑完。
5. **AI 使用紀錄是第一等公民。**佔 60% 配分，從第一天就記，格式見 spec-ai-usage.md §14。

### 0.2 交給不同工具時，各自讀哪一段

| 工具（免費方案） | 讀這些檔案 | 任務 | 產出放哪裡 |
|---|---|---|---|
| Google Antigravity（IDE / CLI） | `AGENTS.md` + 要實作模組對應的 `spec-*.md`（**一次只給一份**，省額度） | 依 spec 生成程式碼與測試，跨檔案 refactor | `src/`、`tests/` |
| GitHub Copilot Free（VS Code） | `spec-detector.md` §7.1 的函式簽名（其他模組找對應 spec） | 行內補全、針對選取段落做 review | 同上 |
| ChatGPT / Claude.ai 免費版 | `spec-eval-test.md`、`spec-delivery.md` §20 | 交叉 code review、Q&A 演練、測試案例補強 | `docs/code_review/` |
| Ollama（本機） | `spec-agent.md` §8.4 | Agent 的 LLM 建議生成 | 執行期輸出 |
| NotebookLM | `outputs/report.md`、`outputs/results.json`、`docs/ai_usage_log.csv` | 摘要、檢查報告是否遺漏重點、產生簡報講稿 | `docs/notebooklm/` |
| Gamma 免費版 / Canva 免費版 | `outputs/slides_outline.md`、`outputs/slides_input.json`、`outputs/figures/*.png` | 產生簡報初稿 | `deliverables/slides.pdf` |

> 每次呼叫 AI 工具都要寫一筆 `docs/ai_usage_log.csv`（spec-ai-usage.md §14）。工具提示詞範本在 spec-ai-usage.md §16。

### 0.3 假設與待確認
- 報告語言：繁體中文為主，技術名詞保留英文（作業允許中文或英文）。
- 作業期限：一週；spec-delivery.md §18 的排程以 7 天規劃。
- Python 3.11+；Windows、macOS、Linux 皆可，另提供 Codespaces / Docker。
- 以下指標目標值是**驗收目標**，不是已量測的結果；實測值由 `results.json` 產生，未達標時如實寫入報告並說明原因（spec-eval-test.md §10.3）。

---

## 1. 目標與評分對應

| 配分 | 要證明的事 | 本專案的對應機制 |
|---|---|---|
| AI 工具使用 60% | 多種免費 AI 工具提升效率、有清楚紀錄 | `ai_usage_log.csv` 自動統計、工具分工矩陣、交叉 review、spec-driven 流程、前後對照 prompt |
| 任務完成 30% | 資料生成與前處理、Agent、CLI 輸出、截圖、README、報告 | `spec-data.md`、`spec-detector.md`、`spec-agent.md`、`spec-eval-test.md` 全部對應題目 4 個 task，並有驗收準則 |
| 報告品質 10% | 2–3 頁報告含架構圖、截圖、AI 工具章節 | spec-report.md §13 報告由 `results.json` 渲染，附架構圖與圖表 |
| 加分 | live demo、低使用門檻 | `make demo` 串流重播、`docker compose up`、Codespaces |

**題目 4 個 task 的對照**

| 題目 Task | 本 spec 章節 | 交付物 |
|---|---|---|
| 1. 資料生成與前處理 | `spec-data.md` | `data/sensor_data.csv`、`outputs/data_quality.json` |
| 2. AI Agent 設計（讀資料、偵測、輸出分數與建議） | `spec-detector.md`、`spec-agent.md` | CLI 警報表、`alerts.jsonl`、`tickets.json` |
| 3. Demo 截圖 | `spec-report.md`、`spec-delivery.md` | `deliverables/screenshots/`、README GIF |
| 4. AI 工具說明 | `spec-ai-usage.md` | 報告 AI 章節、`ai_usage_log.csv` |

---

## 2. 範圍

**必做（P0）**
- 100–500 筆（預設 500）模擬感測資料，含 6 類情境式異常：3 類最終會突破題目門檻、3 類設計上門檻看不到。
- 前處理：缺失值、錯誤碼、標準化、rolling 特徵；**全部為因果式**（只用當下與過去的資料，不用線性內插或置中 window）。
- 兩層偵測（題目門檻 + Isolation Forest）與融合分數、兩種警報類型（BREACH：突破題目門檻；PATTERN：只有 ML 判定異常）。
- Agent：事件（incident）彙整、工具呼叫、建議生成、工單輸出。
- CLI 彩色警報輸出、JSONL log，以及**逐筆重播的即時模式**（`OnlineDetector`；串流結果必須與批次結果一致）。
- 評估、單元測試、覆蓋率、CI。
- `results.json` 驅動的報告與簡報輸入生成。
- AI 使用紀錄與統計。

**加分（P1）**：預測性告警 ETA、告警去重、多 seed 穩健度、消融實驗、Ollama 建議。
**延伸（P2，時間夠才做）**：Discord/Telegram webhook、Streamlit 儀表板、`chat` 自然語言查詢。
**不做**：真實 MES/PLC 串接（只在簡報的上線藍圖說明）、模型線上更新、多設備。

---

## 3. 系統架構

```mermaid
flowchart LR
  A[config.yaml] --> B[Generator<br/>情境式異常注入]
  B --> C[(sensor_data.csv)]
  C --> D[Preprocess<br/>補值/標準化/rolling]
  D --> E[Detector<br/>門檻 + IsolationForest]
  E --> F[Incident Builder<br/>去重/歸因/ETA]
  F --> G[Agent Orchestrator]
  G --> T1[get_recent_readings]
  G --> T2[get_sensor_stats]
  G --> T3[search_sop]
  G --> L[Advisor<br/>Ollama 或範本]
  G --> T4[create_ticket]
  G --> H[CLI Alert / alerts.jsonl / tickets.json]
  E --> I[Evaluator]
  F --> I
  I --> J[(results.json)]
  H --> J
  K[pytest + coverage] --> J
  M[ai_usage_log.csv] --> J
  J --> N[Report Generator]
  N --> O[report.md / html / pdf]
  N --> P[slides_input.json / slides_outline.md]
```

**分工邊界**

| 元件 | 負責 | 禁止 |
|---|---|---|
| Detector（ML + 規則） | 判斷是否異常、給 0–1 分數 | 呼叫 LLM |
| Agent | 決定要查哪些工具、組合情境 | 修改 detector 的分數或警報類型 |
| LLM Advisor | 解釋可能原因、給處置建議 | 改變警報類型、編造不存在的 SOP 編號 |
| Report Generator | 渲染既有結果 | 手寫或重算指標數字 |

### 3.1 設計論點：為什麼門檻之外還需要 ML

題目對異常的定義就是門檻，所以只做門檻偵測並不需要 ML。本專案的做法是：

- **門檻層**只負責題目給定的硬性限制，不為特定故障手寫專屬規則。
- **ML 層（Isolation Forest）**負責門檻看不到的模式：感測器凍結、多參數同步偏移、變異突增，以及突破門檻前的早期偏離。
- 資料中 6 類故障分成 `threshold_visible`（3 類）與 `threshold_blind`（3 類）。blind 組在 threshold-only 下的 recall 於設計上為 0，這是構造結果；要驗證與報告的是 ML 的補強程度、誤報代價與 lead time。
- 若實測 ML 沒有顯著增益，如實報告，不修改資料難度。
- 偵測路徑全部為**因果式**（只用當下與過去的資料），批次與串流共用同一套函式，所以即時模式能以測試證明與批次結果一致。
- 警報只分兩種：**BREACH**（事件內有突破題目門檻）與 **PATTERN**（沒突破門檻，只有 ML 判定異常），不依分數大小切嚴重度。

詳見 `spec-detector.md` §7.0 與 `spec-eval-test.md` §10.3。

---

## 4. Repo 結構

```
factory-alert-agent/
├── SPEC.md                    # 總覽與索引（本文件）
├── AGENTS.md                  # 給 coding agent 的專案慣例（工具自動讀取，保持精簡）
├── README.md                  # Quickstart + 架構圖 + 範例輸出 + GIF
├── config.yaml                # 全部可調參數（spec-data.md §5）
├── requirements.txt
├── Makefile
├── Dockerfile / docker-compose.yml
├── .devcontainer/devcontainer.json
├── .github/workflows/ci.yml
├── data/
│   └── sensor_data.csv        # 產生物（需一併繳交）
├── knowledge/
│   └── sop.yaml               # 維修 SOP 知識庫（AI 產生的示意內容）
├── prompts/
│   ├── advisor_v1.md          # prompt 版本管理
│   ├── advisor_v2.md
│   └── advisor_v3.md
├── src/factory_agent/
│   ├── __init__.py
│   ├── config.py              # 載入/驗證 config
│   ├── generator.py           # 資料生成 + 異常注入
│   ├── preprocess.py          # 清理 + 特徵
│   ├── detector.py            # 門檻、IF、融合、警報類型
│   ├── incidents.py           # 去重、歸因、fault_hint、ETA
│   ├── online.py              # OnlineDetector：逐筆即時偵測與事件狀態機
│   ├── tools.py               # Agent 工具
│   ├── advisor.py             # Template / Ollama advisor
│   ├── agent.py               # Orchestrator + trace
│   ├── evaluate.py            # 指標、消融、多 seed
│   ├── results.py             # 組裝 results.json
│   ├── report.py              # 報告 + 簡報輸入生成
│   ├── ai_log.py              # AI 使用紀錄讀寫與統計
│   ├── cli.py                 # Typer CLI
│   └── templates/
│       ├── report.md.j2
│       └── slides_outline.md.j2
├── scripts/run_tests.py       # pytest + coverage → test_results.json
├── tests/                     # spec-eval-test.md §11
├── docs/
│   ├── spec/                  # 詳細規格 spec-*.md（見本文件索引）
│   ├── ai_usage_log.csv
│   ├── code_review/           # round1.md, round2.md
│   ├── notebooklm/            # NotebookLM 產出的摘要與講稿
│   └── screenshots_free_plans/# 免費方案證明截圖
├── outputs/                   # 全部為產生物，見 spec-report.md §13
└── deliverables/              # 最終繳交：report.pdf、slides.pdf、screenshots/
```

---

## 索引：詳細規格在哪裡

| 檔案（`docs/spec/`） | 章節 | 實作對應 | 誰會讀 |
|---|---|---|---|
| `spec-data.md` | §5 設定檔、§6 資料與前處理 | `config.py`、`generator.py`、`preprocess.py` | Antigravity、Copilot |
| `spec-detector.md` | §7 偵測、事件、ETA | `detector.py`、`incidents.py` | Antigravity、Copilot |
| `spec-agent.md` | §8 Agent、§9 CLI 與 Makefile | `tools.py`、`advisor.py`、`agent.py`、`cli.py` | Antigravity、Ollama prompt 設計 |
| `spec-eval-test.md` | §10 評估、§11 測試 | `evaluate.py`、`tests/` | Antigravity、ChatGPT / Claude 交叉 review |
| `spec-report.md` | §12 `results.json`、§13 報告與簡報輸入 | `results.py`、`report.py` | NotebookLM、Gamma、Canva |
| `spec-ai-usage.md` | §14 AI 紀錄、§15 免費合規、§16 提示詞 | `ai_log.py` | 你自己（60% 配分的證據） |
| `spec-delivery.md` | §17 打包、§18 排程、§19 亮點、§20 Q&A、§21 風險 | CI、Docker、README | 你自己（面試準備） |

另有根目錄的 `AGENTS.md`：coding agent 自動讀取的硬性規則，保持精簡。

**共用契約只定義一次**：`config.yaml` 在 `spec-data.md` §5；`results.json` 結構在 `spec-report.md` §12；`Advice` 資料結構在 `spec-agent.md` §8.3。其他檔案只引用，不複製。

**建議使用順序**：先讀本文件 → 依 `spec-delivery.md` §18 的排程逐日實作 → 每個模組只把對應的 `spec-*.md` 和 `AGENTS.md` 給 AI 工具。

**里程碑摘要**（細節見 `spec-delivery.md` §18）：D1 資料與前處理 → D2 偵測 → D3 Agent 與 CLI → D4 評估、review、品質門檻 → D5 報告與打包 → D6 簡報 → D7 預演與繳交。
