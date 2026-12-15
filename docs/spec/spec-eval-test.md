# 評估與測試規格

> 屬於 Smart Factory Alert Agent 專案｜總覽與索引：`SPEC.md`
> 涵蓋：§10 評估、§11 測試
> 用途：實作 `evaluate.py` 與 `tests/` 時讀這份；也是 code review 的依據。

---

## 10. 評估規格

### 10.1 指標

| 層級 | 指標 |
|---|---|
| 列層級 | precision、recall、F1、FPR、confusion matrix；三種方法並列：**threshold only（題目門檻）/ IF only / 融合** |
| 事件層級 | 事件偵測率（有任一警報落在真實事件前後 `event_tolerance_rows` 筆內）、偵測延遲（第一個警報相對事件起點的筆數，平均與最大）、**誤報事件數**（未與任何真實事件重疊的 incident）每 100 筆正常資料 |
| 即時性 | 串流與批次一致性（通過 / 失敗）、每筆處理延遲 p50 / p95（不含 LLM） |
| 各 fault_type | recall、偵測延遲、**lead time**（第一個警報比第一次突破門檻早幾筆；僅 threshold_visible 類別） |
| 門檻可見性分組 | `threshold_visible` 與 `threshold_blind` 兩組各自的 recall，三種方法並列 |
| 分類 | incident 的 `fault_hint` 與真實類型的一致率（混淆表） |
| 穩健度 | seeds 0–19 的 F1 平均 ± 標準差（最終 demo 用 seed 42） |
| 消融 | ① threshold only ② IF only ③ 融合（max，預設）④ 融合（weighted）⑤ 融合但移除 rolling 特徵 ⑥ 融合但移除 hard_breach_floor |

**window 的影響**：rolling 特徵只含過去資料，異常開始後要過幾筆才會反應，事件結束後也會拖尾幾筆；sensor_stuck 需連續 5 筆相同才看得出來。因此列層級的 recall 與誤報會受影響，**判讀以事件層級為主**；列層級仍照實報告，並在報告中說明原因。

### 10.2 避免過擬合的規則
- 門檻與權重**只能在開發用 seeds（100–109）上調整**，最終指標在 seeds 0–19 上報告，並把調參過程寫入報告。
- `eval.robustness_seed_start`、`eval.robustness_seed_count` 與 `eval.max_false_incidents_per_100` 設定穩健度 seeds 與開發集誤報限制；預設分別對應 seeds 0–19 與每 100 筆 2 件。
- 不得為了讓指標好看而修改資料生成器的異常難度。

### 10.3 驗收目標（待實測驗證）

| 項目 | 目標 |
|---|---|
| 融合 F1（列層級，seed 42） | ≥ 0.75 |
| 融合 recall：`threshold_visible` 組 | ≥ 0.85 |
| 融合 recall：`threshold_blind` 組 | ≥ 0.70 |
| threshold only 在 `threshold_blind` 組的 recall | 照實報告；設計上為 0，**不列為成果** |
| 融合在 `threshold_visible` 組不低於 threshold only | 是 |
| 融合 F1 優於 threshold only 與 IF only | 是 |
| 事件偵測率 | 全部 ≥ 90%；`threshold_blind` 組 ≥ 80% |
| 平均偵測延遲 | ≤ 3 筆 |
| 每 100 筆正常資料的誤報事件數 | ≤ 2 |
| 串流與批次結果一致 | 是（T-STR-01） |
| 每筆處理延遲 p95（不含 LLM） | < 50 ms（實測值照實報告） |
| lead time 中位數（overheat、bearing_wear） | ≥ 0 筆（不晚於門檻）；照實報告實測值 |
| seeds 0–19 F1 標準差 | ≤ 0.08 |

**如何解讀這些目標**
- `threshold_blind` 組的 threshold-only 結果是構造出來的，不是發現。報告要驗證並說明的是：ML 補上盲區的程度、付出的誤報代價、以及對 visible 組是否更早預警。
- 若融合沒有優於 threshold only，或 `threshold_blind` 組 recall < 0.5：如實呈現，分析原因（例如 `sensor_stuck` 或 `variance_burst` 的 IF 分數、特徵是否足夠），**不得修改資料生成器的難度來讓數字好看**。這種誠實的分析在面試時比漂亮的數字更有說服力。

---

## 11. 測試規格

### 11.1 測試清單

| ID | 檔案 | 驗證內容 |
|---|---|---|
| T-CFG-01 | test_config | 缺欄位、型別錯、範圍不合理會拋出清楚錯誤 |
| T-GEN-01 | test_generator | 正常列落在 normal range 內 |
| T-GEN-02 | test_generator | 各類異常事件數量等於 config |
| T-GEN-03 | test_generator | 相同 seed 產生完全相同的資料；不同 seed 不同 |
| T-GEN-04 | test_generator | baseline 區段無異常、無缺失、無錯誤碼 |
| T-GEN-05 | test_generator | timestamp 遞增、無重複、間隔一致 |
| T-GEN-06 | test_generator | 事件互不重疊且間隔 ≥ `min_event_gap` 筆 |
| T-GEN-07 | test_generator | sensor_stuck 區段三個感測器的 std = 0 |
| T-GEN-08 | test_generator | `threshold_blind` 組所有事件的每一列、每個感測器皆**未超過**題目異常門檻（性質測試） |
| T-GEN-09 | test_generator | variance_burst 區段的值全落在 normal range 內，且 rolling std 平均 ≥ 2 倍 baseline 的 rolling std 平均 |
| T-GEN-10 | test_generator | `threshold_visible` 組每個事件至少有一列突破題目門檻；事件放不下時拋出明確錯誤 |
| T-PRE-01 | test_preprocess | -999 轉為 NaN 並被補值 |
| T-PRE-02 | test_preprocess | 處理後特徵無 NaN / inf |
| T-PRE-03 | test_preprocess | scaler 只受 baseline 影響（改動非 baseline 資料，參數不變） |
| T-PRE-04 | test_preprocess | ffill 不超過 `ffill_limit`；超過者保持 NaN 並標為 unscorable；**程式中不得出現內插或置中 window** |
| T-PRE-05 | test_preprocess | **因果性**：改動第 k 筆之後的任何資料，第 k 筆及之前的特徵完全不變；暖機期列皆為 unscorable |
| T-DET-01 | test_detector | 門檻層：區間內與灰色地帶皆為 0；剛好等於門檻不算 breach；略超過才算 breach；vibration 下側不判定 |
| T-DET-02 | test_detector | hard_breach 為任一感測器 breach；rule_score 只會是 0 或 1 |
| T-DET-03 | test_detector | 門檻層**不含**故障專屬規則：凍結資料與變異突增資料的 rule_score 皆為 0，但 IF 分數 ≥ alert_threshold（合成資料驗證） |
| T-DET-04 | test_detector | if_score 落在 [0, 1]；baseline 的 99 百分位約為 0.5 |
| T-DET-05 | test_detector | 融合（max）：hard_breach 時分數 ≥ floor；無 breach 時等於 if_score |
| T-DET-08 | test_detector | `alert_type`：有 breach 的警報為 BREACH，只有 IF 觸發為 PATTERN，非警報為 None；不存在 INFO / WARNING / CRITICAL |
| T-DET-09 | test_detector | `pattern_escalate_rows > 0` 時 PATTERN 連續超過 N 筆升級為 BREACH 等級且 `escalated = true`；為 0 時不升級 |
| T-DET-06 | test_detector | 偵測流程不讀取 label / fault_type（刪除這兩欄結果不變） |
| T-DET-07 | test_detector | weighted 融合（消融用）數值正確，且 `fusion` 設定值不合法時拋出錯誤 |
| T-INC-01 | test_incidents | 間隔 ≤ gap 的警報合併，> gap 的分開 |
| T-INC-02 | test_incidents | dominant_sensor 與 fault_hint 在六類合成案例上都正確（含凍結、變異突增、多參數偏移） |
| T-INC-03 | test_incidents | ETA：50°C 起每分鐘 +0.5°C → 4.0 分鐘；無上升趨勢 → null |
| T-AGT-01 | test_agent | 工具呼叫順序正確，trace 完整寫入 |
| T-AGT-02 | test_advisor | TemplateAdvisor 輸出通過 Advice schema |
| T-AGT-03 | test_advisor | Ollama 不可用（mock 連線失敗）時自動 fallback |
| T-AGT-04 | test_advisor | LLM 回傳的 `alert_type` 與分數被覆蓋、不存在的 SOP 編號被剔除 |
| T-AGT-05 | test_advisor | LLM 回傳非法 JSON 時重試後 fallback |
| T-AGT-06 | test_agent | 只有 `ticket_alert_types` 內的事件（預設 BREACH）建立工單 |
| T-AGT-07 | test_agent | 串流模式下事件開啟時立即輸出範本建議；LLM 建議延遲完成時以 `advice_updated` 補上，不阻塞下一筆 |
| T-AGT-08 | test_agent | 啟用 Ollama advisor 並 mock 成功回應時，警報輸出與 trace 記錄 `source=ollama` 且未 fallback |
| T-EVL-01 | test_evaluate | 指標函式在手算的小例子上結果正確 |
| T-EVL-02 | test_evaluate | 事件層級偵測率（含 tolerance）、延遲、lead time、誤報事件數計算正確 |
| T-EVL-03 | test_evaluate | 分組（threshold_visible / threshold_blind）recall 在手算小例子上正確 |
| T-E2E-01 | test_e2e | 小型資料（n=200）跑完整 pipeline，產生所有輸出檔 |
| T-E2E-02 | test_e2e | 事件偵測率達到 §10.3 目標 |
| T-STR-01 | test_online | **串流與批次一致**：`fused_score`、`is_alert`、事件起訖與關閉時的最終事件欄位相同（1e-9 內） |
| T-STR-02 | test_online | 事件狀態機：警報立即開啟事件；連續 `incident_gap + 1` 筆非警報才關閉 |
| T-STR-03 | test_online | 暖機期與 unscorable 列回傳 `scored = False`，且不產生警報 |
| T-DEMO-01 | test_demo_server | 故障輸入依 config 範圍驗證；各故障訊號逐列通過 OnlineDetector；PATTERN / BREACH 與 SOP 建議只取自實際偵測事件 |
| T-RPT-01 | test_report | 報告中出現的每個數字都能在 results.json 找到 |
| T-RPT-02 | test_report | `slides_input.json` 通過 schema 驗證，引用的圖檔存在 |
| T-RPT-03 | test_report | `results.json` 缺欄位時報告生成給出明確錯誤，不產生半成品 |
| T-LOG-01 | test_ai_log | CSV 格式錯誤會被拒絕；統計（總時數、節省比例、工具數）正確 |

### 11.2 品質門檻
- 全部測試通過；覆蓋率 ≥ 80%（`pytest-cov`）。
- `ruff check` 與 `mypy` 無錯誤。
- CI（GitHub Actions）每次 push 都跑 lint + test；README 放 badge。

### 11.3 AI Code Review 流程（算進 60% 配分）
1. Round 1：把 `src/` 貼給兩個不同的免費工具（例如 Copilot 與 ChatGPT），使用固定 review prompt（spec-ai-usage.md §16.2），輸出存 `docs/code_review/round1_<tool>.md`。
2. 整理成表：問題、嚴重度、是否採納、處理方式。
3. refactor 後 Round 2，記錄剩餘問題數；兩輪的 diff 與問題數寫入 `results.json` 的 `ai_usage.code_review`。
