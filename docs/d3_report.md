# D3 執行報告

## 完成範圍

- 完成 `tools.py`：`get_recent_readings`、`get_sensor_stats`（只用當下以前的資料）、`search_sop`（先比對 fault_type，再比對關鍵字，最多 2 筆）、`create_ticket`。
- 完成 `advisor.py`：預設的 `TemplateAdvisor`（離線）與可選的 `OllamaAdvisor`。後者有 guardrails：`alert_type` 強制改回偵測層的值、剔除知識庫外的 SOP 編號、非法 JSON 重試後退回範本，並在 trace 標記 `fallback`。
- 完成 `agent.py`：固定順序的工具呼叫（`agent.mode` 相當於 `fixed`），BREACH 優先、再依分數由高到低處理；每一步寫入 `agent_trace.jsonl`；只有 `ticket_alert_types`（預設 BREACH）建立工單。
- 完成 `online.py`：`OnlineDetector` 逐筆處理，與批次共用 `threshold_check`、`iforest_scores`、`fuse`，以及事件彙整函式。
- 完成 CLI：`detect` 輸出 §8.5 框框格式警報；`stream` 以 Rich 即時表格顯示每筆處理延遲，事件開啟時立即輸出範本建議，LLM 建議完成後以 `advice_updated` 補上。
- 新增相依套件 `rich`（MIT 授權、免費、不需要 API 金鑰），已加入 `requirements.txt` 與 `pyproject.toml`。

## 測試與品質檢查

| 項目 | 結果 |
|---|---:|
| pytest | 54 passed |
| 整體覆蓋率 | 96.3% |
| Ruff lint | 通過 |
| Ruff format check | 通過（25 個檔案） |
| mypy | 通過（12 個 source files） |
| T-AGT-01–07 | 全部有對應測試並通過 |
| T-STR-01–03 | 全部有對應測試並通過 |

T-AGT-02–05 依 `spec-eval-test.md` §11 放在 `tests/test_advisor.py`；共用 fixture 移至 `tests/conftest.py`。

## 實際輸出（seed 42，`use_ollama: false`）

| 項目 | 數值 |
|---|---:|
| 事件數 | 19（BREACH 6、PATTERN 13） |
| 有 ETA 預測的事件 | 5 |
| 警報（`alerts.jsonl`） | 19，建議來源皆為 template |
| 工單（`tickets.json`） | 6（TCK-0001～0006，僅 BREACH） |
| 串流事件 | opened 19、updated 79、closed 19 |
| 串流處理延遲 p50 / p95 | 26.1 ms / 33.8 ms（380 筆，不含 LLM） |

串流與批次的 `fused_score`、`is_alert`、`alert_type` 與關閉時的最終事件欄位一致（T-STR-01，容許誤差 1e-9）。因 `use_ollama: false`，本次輸出沒有 `advice_updated` 事件；該流程以模擬的 advisor 在測試中驗證。

## 過程中修正的問題

1. **終端警報格式**：原本只印簡單文字，缺少時間區間、ETA、緊急程度，以及 PATTERN 的「未突破門檻，ML 偵測到異常模式」說明行。現依 §8.5 改為框框格式，`detect` 與 `stream` 共用同一個 `format_alert`。
2. **`advice_updated` 延後送出**：原本要等整段串流結束才補上全部 LLM 建議；現在每處理完一筆就送出已完成的建議。
3. **串流延遲過高**：原本每筆警報都從頭重建全部事件，p95 約 130 ms。現在只重算進行中事件的資料，加上 ETA 所需的趨勢歷史（往回找到每個感測器各 `trend_window` 筆有效值），p95 降到約 34 ms，與批次結果仍完全一致。另新增「事件前有缺值」的一致性測試，並確認改成錯誤寫法時該測試會失敗。
4. **工單累積舊資料**：`tickets.json` 原本會沿用前幾次執行的內容，出現 5 筆不屬於本次事件的舊工單，編號也不連續。現在每次執行 `detect` 會先清空，與 `alerts.jsonl` 一致。
5. **範本建議文字**：「Check Verify ...」改為「Suggested checks: Verify ...」。
6. **測試互相影響**：T-AGT-01/06 測試原本會修改共用的 config，現改用複本。

## 規格決策與待確認事項

- `online.py` 呼叫 `incidents.py` 的非公開函式 `_incident_for_range`，以確保串流與批次使用同一套事件計算。若要改成公開介面，需先更新 `spec-detector.md`；本輪未修改規格與 `incidents.py` 的介面。
- Rich 即時表格只顯示最新一筆的狀態，不保留多筆歷史列，避免為顯示筆數新增 config 參數。
- D2 報告記載 `detect` 產生 20 個事件，目前輸出為 19 個。差異在本輪修改前就已存在，撰寫最終報告時應以 `outputs/` 的數字為準。
- 框框格式的對齊只在輸出到檔案時驗證過，尚未在 Windows 終端機直接檢查。

## 主要輸出

- `outputs/alerts.jsonl`、`outputs/tickets.json`、`outputs/agent_trace.jsonl`
- `outputs/incidents.json`、`outputs/detections.csv`
- `outputs/stream_events.jsonl`、`outputs/stream_latency.json`
- `outputs/test_results.json`、`outputs/coverage.json`、`outputs/junit.xml`

D3 未包含 Ollama advisor 實測、prompt 版本比較（`advisor_v2/v3`）、穩健度與消融實驗，以及 `agent.mode: llm_planned`；這些留待 D4 之後。

> 後記：Ollama 實測、prompt 版本比較、穩健度與消融已在 D4 完成，見 `docs/d4_report.md`。
