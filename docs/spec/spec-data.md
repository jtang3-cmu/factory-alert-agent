# 資料與設定規格

> 屬於 Smart Factory Alert Agent 專案｜總覽與索引：`SPEC.md`
> 涵蓋：§5 設定檔、§6 資料與前處理
> 用途：實作 `config.py`、`generator.py`、`preprocess.py` 時讀這份。

---

## 5. 設定檔 `config.yaml`

```yaml
seed: 42

data:
  n_rows: 500
  interval_minutes: 1
  start: "2024-06-03 19:05:00"
  baseline_rows: 120          # 無異常暖機區段；scaler 與 IsolationForest 只在這裡 fit
  min_event_gap: 15           # 異常事件之間至少相隔幾筆
  missing_rate: 0.025
  error_code_rate: 0.006
  error_code: -999.0
  csv_path: data/sensor_data.csv

normal_range:                 # 題目給定
  temp: [45.0, 50.0]
  pressure: [1.00, 1.05]
  vibration: [0.02, 0.04]

abnormal_threshold:           # 題目給定
  temp_high: 52.0
  temp_low: 43.0
  pressure_high: 1.08
  pressure_low: 0.97
  vibration_high: 0.07

faults:                       # 各類異常事件數（共 12 個事件）
  overheat: 2
  pressure_spike: 2
  bearing_wear: 2
  sensor_stuck: 2
  multi_drift: 2
  variance_burst: 2

fault_groups:                 # 僅供評估與測試使用；偵測與 Agent 程式不得讀取
  threshold_visible: [overheat, pressure_spike, bearing_wear]    # 最終會突破題目門檻
  threshold_blind: [sensor_stuck, multi_drift, variance_burst]   # 設計上完全不會突破題目門檻

preprocess:
  rolling_window: 5
  ffill_limit: 3

detector:
  n_estimators: 200
  fusion: max                 # max（預設）| weighted（僅用於消融）
  weighted: {rule: 0.5, iforest: 0.5}   # 只有 fusion=weighted 時使用
  hard_breach_floor: 0.85     # 突破題目門檻時，門檻層給融合分數的下限
  flatline_eps: 1.0e-6        # fault_hint 判斷「凍結」用：raw rolling std 小於此值
  burst_rstd_z: 3.0           # fault_hint 判斷「變異突增」用：事件內平均 rstd z 分數下限
  affected_share: 0.25        # 事件內貢獻占比 ≥ 此值的感測器視為受影響
  alert_threshold: 0.5
  pattern_escalate_rows: 0    # PATTERN 警報連續超過幾筆後升級為 BREACH 等級；0 = 關閉
  incident_gap: 2             # 間隔 ≤ 2 筆的警報合併為同一事件
  trend_window: 10

agent:
  use_ollama: false
  ollama_url: http://localhost:11434
  ollama_model: qwen2.5:7b
  ollama_timeout_s: 60
  ollama_max_retries: 2
  ticket_alert_types: [BREACH]   # 哪些警報類型會建立工單
  async_advice: true          # 串流模式下，LLM 建議在背景產生後補上，不阻塞逐筆處理

eval:
  event_tolerance_rows: 3     # 事件層級比對：警報落在真實事件前後 k 筆內都算命中（列層級維持嚴格）

paths:
  outputs: outputs
  figures: outputs/figures
  sop: knowledge/sop.yaml
  ai_log: docs/ai_usage_log.csv
```

**驗收**：`config.py` 用 pydantic 驗證；缺欄位、型別錯、範圍不合理（例如 `normal_range` 下限大於上限、`baseline_rows >= n_rows`）要拋出清楚的錯誤訊息。

---

## 6. 資料規格（對應題目 Task 1）

### 6.1 CSV 格式
欄位與題目一致，並多一欄 `fault_type` 當 ground truth：

| 欄位 | 型別 | 說明 |
|---|---|---|
| timestamp | datetime | 每分鐘一筆，遞增、無重複 |
| temp | float | °C |
| pressure | float | 壓力 |
| vibration | float | 震動 |
| label | str | `normal` / `abnormal`（題目要求欄位） |
| fault_type | str | `normal` / `overheat` / `pressure_spike` / `bearing_wear` / `sensor_stuck` / `multi_drift` / `variance_burst`（評估用；偵測程式**不得讀取**） |

> 若題目需要嚴格的 5 欄格式，另輸出 `sensor_data_brief.csv`（不含 `fault_type`）。

### 6.2 正常資料產生
- `temp ~ N(47.5, 0.9)`、`pressure ~ N(1.025, 0.008)`、`vibration ~ N(0.030, 0.004)`，截斷在 normal range 內。
- 加一個週期很長的緩慢飄移（振幅約 normal 範圍的 10%）。
- temp 與 pressure 弱正相關（相關係數約 0.3），讓資料更像真實設備。
- 前 `baseline_rows` 筆**不得注入異常**。

### 6.3 異常注入（情境式，事件不重疊，間隔至少 `min_event_gap` 筆）

故障分成兩組，這是整個專案的核心設計（理由見 `spec-detector.md` §7.0）：

| 組別 | fault_type | 注入行為 | 長度 | label 規則 | 是否突破題目門檻 |
|---|---|---|---|---|---|
| threshold_visible | overheat | temp 從 48 線性升到峰值 53–57，vibration 同步 +0.005~0.01 | 12–18 | 進度 ≥ 35% 的列標 abnormal | 是（後段） |
| threshold_visible | pressure_spike | pressure 突然跳到 1.09–1.15，持續數筆後回落 | 3–5 | 全段 abnormal | 是 |
| threshold_visible | bearing_wear | vibration 從 0.04 線性升到 0.08–0.11 | 15 | 進度 ≥ 35% 的列標 abnormal | 是（後段） |
| threshold_blind | sensor_stuck | 三個感測器數值完全凍結（flatline），值落在正常範圍內 | 8 | 全段 abnormal | **否** |
| threshold_blind | multi_drift | temp 50.5–51.5、pressure 1.055–1.075、vibration 0.05–0.065 同時偏離，皆未超過異常門檻 | 10 | 全段 abnormal | **否** |
| threshold_blind | variance_burst | 三個感測器在**正常範圍內**快速來回擺盪（交替靠近範圍上下緣），使 rolling std 約為 baseline 的 2 倍以上 | 10–12 | 全段 abnormal | **否** |

- `threshold_blind` 組的每一列、每個感測器都必須**嚴格不超過**題目的異常門檻；這是性質測試（見 `spec-eval-test.md` §11，T-GEN-08、T-GEN-09）。
- `threshold_visible` 組的每個事件至少要有一列突破門檻（T-GEN-10）。
- 每類事件的起點由 seeded RNG 決定；同一 seed 必須完全可重現。
- 事件必須全部放在 baseline 區段之後；**放不下時要拋出明確錯誤**，不得靜默減少事件數。
- `fault_type` 只標在 `label == abnormal` 的列，其餘為 `normal`。
- 預期異常列約占全部的 20%（估算，實際數字見 `data_quality.json`）。這比真實工廠高很多，報告的限制章節必須說明。

### 6.4 缺失與錯誤碼
- 隨機把 `missing_rate` 比例的儲存格設為 NaN，`error_code_rate` 比例改為 `-999.0`。
- 注入位置不得落在 baseline 區段，避免汙染 scaler。

### 6.5 前處理（`preprocess.py`）
1. 驗證 schema（欄位、型別）；timestamp 排序、去重；檢查間隔是否規律並回報。
2. `-999` → NaN；**只用 forward-fill**（最多 `ffill_limit` 筆）補值，**不使用線性內插或任何未來資料**（因果式，才能支援即時）。補不了的列標記為 `unscorable`，不進 IF 評分，並回報筆數。
3. 特徵（每個感測器各 3 個，共 9 維；**一律為因果式**：rolling 只含當下與過去；前 `rolling_window − 1` 筆湊不滿 window，與 `delta_*` 無法計算的第 1 筆，皆標記為暖機期 `unscorable`，不參與 IF 訓練與評分）：
   - `z_*`：以 baseline 區段的平均與標準差標準化。
   - `rstd_*`：rolling std（window = 5），同樣以 baseline 統計量標準化。
   - `delta_*`：一階差分，同樣標準化。
   - 另外保留**未標準化**的 rolling std（`rstd_raw_*`）作為獨立欄位，只供 `fault_hint` 判斷使用，**不放進 IF 特徵矩陣**。
   - 特徵集維持 9 維；若要擴充（例如 rolling std 對 baseline 的比值），只能在開發用 seeds 上評估後決定（`spec-eval-test.md` §10.2）。
4. **scaler 與 IF 只用 baseline 區段（扣除暖機期，約 `baseline_rows − rolling_window + 1` 筆）fit**；測試要驗證改動非 baseline 資料不會改變 scaler 參數（防資料洩漏）。
5. 輸出 `outputs/data_quality.json`：總列數、各欄缺失筆數、錯誤碼筆數、補值筆數、無法補值筆數、不可評分（unscorable）列數、各 fault_type 與各組（threshold_visible / threshold_blind）的筆數與比例。

**驗收**：所有可評分列的特徵矩陣無 NaN/inf；特徵具因果性（改動第 k 筆之後的資料，第 k 筆及之前的特徵不變，T-PRE-05）；`data_quality.json` 的缺失與補值數量與注入紀錄一致。

## Local fault injection test station

The local web test station starts from the configured fault-free baseline, appends a seeded signal generated for the selected fault pattern, then runs the existing causal preprocessing and OnlineDetector row by row. The selected fault name is used only to prepare signal samples; it must not be passed to the detector, used to force an alert type, or used by the Agent to choose an SOP. The `demo` config block defines editable signal defaults and replay controls. Keep each default within or beyond the configured normal ranges and anomaly thresholds as appropriate for its selected test pattern. The API must validate browser values against config-derived bounds.

```yaml
demo:
  server_port: 8000
  max_request_bytes: 16384
  recovery_rows: 5
  step_delay_ms: 400
  overheat_peak_temp: 55.0
  pressure_spike_pressure: 1.12
  bearing_wear_peak_vibration: 0.095
  sensor_stuck_sensor: vibration
  sensor_stuck_value: 0.03
  multi_drift_temp: 51.0
  multi_drift_pressure: 1.06
  multi_drift_vibration: 0.057
  variance_fraction: 0.1
  variance_fraction_min: 0.01
  variance_fraction_max: 0.49
  input_margin_factor: 3.0
```
