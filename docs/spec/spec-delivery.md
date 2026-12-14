# 打包、排程與簡報要點

> 屬於 Smart Factory Alert Agent 專案｜總覽與索引：`SPEC.md`
> 涵蓋：§17 打包、§18 排程、§19 亮點、§20 Q&A、§21 風險
> 用途：整理繳交內容與準備面試時讀這份。

---

## 17. 打包與重現

### 17.1 CI（`.github/workflows/ci.yml`）
```yaml
name: ci
on: [push, pull_request]
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: {python-version: "3.11"}
      - run: pip install -r requirements.txt ruff mypy
      - run: ruff check src tests
      - run: mypy src
      - run: make all
      - uses: actions/upload-artifact@v4
        with: {name: outputs, path: outputs/}
```

### 17.2 Codespaces / Docker
- `.devcontainer/devcontainer.json`：Python 3.11 映像，`postCreateCommand: make setup`；面試官點開即可 `make all`。
- `docker-compose.yml`：服務 `app`（執行 pipeline）與可選的 `ollama`（`profile: llm`）。

### 17.3 README 必備
三行 Quickstart、架構圖、範例終端輸出與 GIF（`vhs` 或 asciinema 錄製）、config 說明、疑難排解、免費工具聲明。

### 17.4 最終繳交清單（`deliverables/`）
- [ ] `report.pdf`（2–3 頁）
- [ ] `slides.pdf`（含 AI 工具介紹、結果報告、截圖或 GitHub 連結）
- [ ] GitHub repo 連結（含 `data/sensor_data.csv`、README、requirements.txt）
- [ ] `screenshots/`：資料載入、偵測、警報輸出
- [ ] `docs/ai_usage_log.csv` 與 `code_review/`

---

## 18. 排程與完成定義（DoD）

| 天 | 內容 | 完成定義 |
|---|---|---|
| D1 | repo、config、AGENTS.md、CI 骨架；generator + preprocess + 對應測試；開始 AI 紀錄與免費方案截圖 | T-CFG、T-GEN、T-PRE（含 T-PRE-05 因果性）全過；`make data` 可跑 |
| D2 | detector + incidents；`evaluate` 基本版 | T-DET、T-INC 全過；三種方法指標表產出 |
| D3 | tools + advisor + agent；`OnlineDetector` 與 `stream`；CLI 警報 | T-AGT、T-STR 全過；串流與批次一致；終端警報範例正確 |
| D4 | 穩健度、消融、Ollama advisor、prompt 版本比較；兩輪 AI code review；覆蓋率 ≥ 80% | CI 綠燈；review 紀錄完成 |
| D5 | `results.py`、`report.py`、簡報輸入；Docker / Codespaces；README + GIF | `make all` 一鍵產出 spec-report.md §13 全部檔案；T-RPT 全過 |
| D6 | 用 NotebookLM 檢查報告與產生講稿；Gamma/Canva 生成簡報；補截圖；人工修訂 | 報告 ≤ 3 頁；簡報 12 頁 |
| D7 | 預演兩次並計時；錄備用 demo 影片；Q&A 演練；檢查繳交清單後寄出 | §17.4 清單全勾 |

**進度落後時的砍除順序**（由後往前）：chat 模式 → Streamlit → webhook → Ollama advisor（保留範本）→ 消融 → 多 seed。P0 項目不得砍。

---

## 19. 亮點與差異化（簡報重點）

1. **門檻與 ML 的清楚分工**：6 類異常中有 3 類（凍結、多參數偏移、變異突增）設計上不會突破題目門檻，用來展示 ML 的互補性；同時誠實揭露這是刻意設計，並用 lead time 驗證 ML 對漂移型異常能更早預警。
2. **預測性告警**：ETA 讓警報從「已經壞了」變成「預計 N 分鐘後會壞」。
3. **告警去重與歸因**：事件化 + 主要感測器，對應實際產線的告警疲勞問題。
4. **嚴謹評估**：baseline-only fit、開發/測試 seeds 分離、消融、多 seed 標準差。
5. **結果驅動報告**：報告、簡報輸入皆由 `results.json` 渲染，並有測試驗證數字一致。
6. **AI 工作流可量化**：多工具分工、兩輪交叉 review、prompt 版本比較、使用紀錄統計。
7. **本機 LLM 的理由**：工廠資料不外流、可離線運作；LLM 受 guardrails 約束。
8. **低門檻重現**：`make all`、Docker、Codespaces。
9. **即時模式與批次一致**：偵測路徑為因果式，並以測試證明串流與批次結果相同。

---

## 20. 預期 Q&A 與回答要點

| 問題 | 回答要點 |
|---|---|
| 為什麼用 Isolation Forest？ | 資料量小、無需大量標註、可解釋、速度快；只用 baseline fit 做 novelty detection；資料量變大再評估 Autoencoder/LSTM |
| 沒有標註怎麼定門檻？ | 門檻層用題目與領域給定的門檻；IF 分數以 baseline 分位數校準；上線後以人工回饋迴圈調整 |
| 異常的定義就是門檻，為什麼還需要 ML？ | 門檻只能抓「已知的單點越界」。凍結、多參數同步偏移、變異突增的值都還在正常範圍內，門檻看不到；ML 從 baseline 學習整體模式，也能在突破門檻前提早預警。這三類是我刻意設計的盲區，所以 threshold-only 在那三類必然為 0，我報告的是 ML 補上的程度、誤報代價與 lead time，而不是把它當成發現 |
| 誤報太多怎麼辦？ | 事件去重、BREACH / PATTERN 分流、`alert_threshold` 依誤報目標校準、回饋學習 |
| LLM 幻覺怎麼控制？ | 警報類型與分數由偵測層決定、SOP 檢索限定來源、JSON schema 驗證、fallback 範本 |
| 這是真正的即時嗎？ | 是模擬即時：`OnlineDetector` 逐筆處理，特徵只用過去資料，並通過串流與批次一致性測試；每筆處理延遲目標 < 50 ms（實測值見 results.json），LLM 建議非同步補上。真實部署只需把資料來源換成 MQTT / OPC-UA |
| 資料是模擬的，結果可信嗎？ | 誠實說明限制；異常設計涵蓋易/中/難；多 seed 驗證；上線需真實資料重新校準 |
| 如何擴展到 1000 台設備？ | 以設備為單位的模型與門檻設定檔、批次推論、edge 部署、集中式事件彙整 |
| 哪些是你做的、哪些是 AI 做的？ | 用 AI 使用紀錄的「採用/捨棄」與 `manual_changes` 說明你的決策；spec、驗收準則與評估設計由你主導 |
| 這是 Agent 還是 pipeline？ | 誠實說明目前模式（fixed orchestration + LLM 推理），以及 `llm_planned` 的規劃 |

---

## 21. 風險與對策

| 風險 | 對策 |
|---|---|
| 免費額度用完（Antigravity、Gamma） | 大任務才用 agent，小任務用補全；簡報先備妥大綱再一次生成；保留 ChatGPT/Claude 免費版作備援 |
| 免費方案條件改變 | 開工第一天驗證並截圖；報告註明驗證日期 |
| 指標未達目標 | 如實呈現並分析；用消融與錯誤案例說明 |
| ML 相對門檻沒有顯著增益 | 如實呈現；說明 threshold-only 已足夠的情境，聚焦在盲區補強、lead time 與誤報代價；不修改資料生成難度 |
| 串流延遲過高或與批次不一致 | 批次與串流共用同一套函式；T-STR-01 自動檢查；LLM 非同步 |
| Ollama 在面試電腦跑不動 | 預設 TemplateAdvisor；備用 demo 影片 |
| 現場 demo 失敗 | `make demo` 離線可跑；預錄影片；截圖備案 |
| AI 生成程式碼自己看不懂 | 每個模組合併前自己讀過並能口頭說明；Q&A 演練 |
| 數字不一致 | T-RPT-01 自動檢查；NotebookLM 再核對一次 |
