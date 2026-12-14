# CHANGES

## v1.1 → v1.2

### 為什麼改
1. **要支援即時（模擬即時）**：題目目標寫「real-time alerts」。原本的前處理用線性內插（會用到未來資料）、事件彙整是離線的，無法即時。
2. **嚴重度切點沒有依據**：0.35、0.8 是我設定的數字，INFO 又不屬於警報，語意不清；只靠 ML 的異常也很難到 CRITICAL。
3. **window 會讓列層級指標失真**：rolling 特徵有延遲與拖尾，需要事件層級的容許範圍。

### 決策摘要
| 項目 | 改成 |
|---|---|
| 嚴重度 | 移除 INFO / WARNING / CRITICAL 與 0.35、0.8 切點。警報只有兩種：**BREACH**（事件內有突破題目門檻）與 **PATTERN**（只有 ML 判定異常）。分數保留作為信心程度 |
| 警報門檻 | 只剩 `alert_threshold` 一個，依「每 100 筆正常資料誤報事件數 ≤ 2」在開發用 seeds 上決定 |
| 升級 | 新增 `pattern_escalate_rows`，**預設 0（關閉）**；> 0 才會讓持續太久的 PATTERN 升為 BREACH 等級 |
| 補值 | **只用 forward-fill**，不內插；補不了的列標為 `unscorable` |
| 特徵 | 一律 trailing window；暖機期（前 `rolling_window − 1` 筆）不訓練不評分；baseline 實際可用約 116 筆 |
| 即時 | 新增 `OnlineDetector`（`online.py`）；`stream` 升為 P0；串流與批次必須一致（T-STR-01）；LLM 建議非同步補上 |
| 評估 | 新增 `eval.event_tolerance_rows: 3`；事件層級用 tolerance，列層級維持嚴格；誤報改算「誤報事件數」；新增即時性指標；判讀以事件層級為主 |
| 工單 | 預設只有 BREACH 建立工單（`ticket_alert_types`） |

### 變更的檔案（相對 v1.1）
`SPEC.md`、`AGENTS.md`（新增規則 14–15，調整 6、12）、`docs/spec/spec-data.md`、`docs/spec/spec-detector.md`（新增 §7.6，改 §7.4）、`docs/spec/spec-agent.md`、`docs/spec/spec-eval-test.md`（新增 T-PRE-05、T-DET-08/09、T-AGT-07、T-STR-01/02/03，修改 T-PRE-04、T-DET-05、T-AGT-04/06、T-EVL-02）、`docs/spec/spec-report.md`、`docs/spec/spec-delivery.md`。
未變更：`docs/spec/spec-ai-usage.md`。

### D1 受影響的部分（v1.2 新增）
- **`preprocess.py`**：移除線性內插（`interpolate`）與任何 `center=True`；補不了的列標 `unscorable`；暖機期標 `unscorable`；scaler 只用扣除暖機期的 baseline fit。
- **`data_quality.json`**：移除 `filled_by_interp`，新增 `unscorable` 列數。
- **`config.yaml`**：新增 `detector.pattern_escalate_rows`、`agent.ticket_alert_types`、`agent.async_advice`、`eval.event_tolerance_rows`；移除 `detector.severity` 與 `agent.ticket_min_severity`。
- **測試**：T-PRE-04 改為「不得內插」；新增 T-PRE-05（因果性）。
- **`AGENTS.md`**：換成 v1.2 版。

完整的 D1 審視清單（含 v1.1 的項目）見 `D1_REVIEW.md`。

---

## v1.0 → v1.1（摘要）
- 門檻層只用題目門檻，不寫故障專屬規則；融合改 `max`。
- 故障擴為 6 類，分 `threshold_visible` 與 `threshold_blind` 兩組（新增 `variance_burst`；bearing_wear、sensor_stuck 各改 2 個）。
- 評估新增分組 recall 與 lead time，並要求揭露「blind 組 threshold-only 為 0 是設計使然」。
- 新增 §7.0 設計論點、`fault_groups`、`min_event_gap`、`rstd_raw_*`。
