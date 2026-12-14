# AGENTS.md — Smart Factory Alert Agent

給 coding agent 的專案慣例。**先讀這份，再只讀你正在實作的模組對應的 `docs/spec/spec-*.md`。**

## 專案是什麼
工廠設備感測資料的異常告警 Agent：題目門檻 + Isolation Forest 偵測（ML），事件彙整，Agent 呼叫工具並產生建議（LLM 或範本），輸出 CLI 警報與報告。總覽見 `SPEC.md`。

## 指令
- `make setup`：安裝套件　`make all`：測試 → 資料 → 偵測 → 評估 → 報告
- `make test`：pytest + coverage，寫出 `outputs/test_results.json`
- `ruff check src tests`、`mypy src`

## 規格檔對照
| 要做的事 | 讀這份 |
|---|---|
| config、資料生成、前處理 | `docs/spec/spec-data.md` |
| 偵測、事件、ETA | `docs/spec/spec-detector.md` |
| Agent、工具、advisor、CLI | `docs/spec/spec-agent.md` |
| 評估、測試 | `docs/spec/spec-eval-test.md` |
| results.json、報告、簡報輸入 | `docs/spec/spec-report.md` |
| AI 使用紀錄 | `docs/spec/spec-ai-usage.md` |

## 硬性規則
1. Python 3.11；ruff 格式化與 lint；型別標註必填；docstring 用英文。
2. 所有參數來自 `config.yaml`，程式內不得出現魔術數字。
3. **偵測程式不得讀取 `label` 或 `fault_type` 欄位**（只有評估可以）。
4. scaler 與 Isolation Forest **只能用 baseline 區段 fit**。
5. 隨機行為一律用傳入的 seed 建立 `numpy.random.Generator`，同 seed 必須完全可重現。
6. LLM 不能修改分數或警報類型（BREACH / PATTERN）、不能引用 `knowledge/sop.yaml` 之外的 SOP 編號；LLM 失敗時必須 fallback 到範本，不能中斷流程。
7. 報告與簡報中的數字只能來自 `outputs/results.json`，不得手寫或重算。
8. 每個新函式都要有對應的 pytest；測試 ID 對照 `spec-eval-test.md` §11。
9. 不新增付費服務、需要 API 金鑰或需要綁定信用卡的相依套件。
10. 規格不明確時，先在回覆列出假設，不要自行發明需求。
11. 偵測的門檻層**只能使用題目給定的異常門檻**；不得為特定故障寫專屬規則（例如 flatline、變異規則），這些必須由 Isolation Forest 層處理。
12. `fault_hint` 是偵測之後的事後啟發式，只用於 SOP 檢索與建議，不得影響 `is_alert` 或 `alert_type`。
13. `fault_groups` 設定只供評估與測試使用，偵測與 Agent 程式不得讀取。
14. 偵測路徑只能因果計算：只用當下與過去的資料，**不得使用線性內插、置中 window（`center=True`）或任何未來資料**。批次與串流共用同一套特徵與評分函式。
15. 警報類型只有兩種：BREACH（事件內有突破題目門檻）與 PATTERN（只有 ML 判定異常）。不得自行新增嚴重度等級或依分數切分的切點。

## 不要做
- 不要為了讓指標好看而改資料生成器的異常難度。
- 不要在 `docs/ai_usage_log.csv` 以外的地方手寫 AI 使用統計。
- 不要一次修改多個模組的介面；介面變更要先更新對應的 spec。
