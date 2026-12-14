# 偵測規格

> 屬於 Smart Factory Alert Agent 專案｜總覽與索引：`SPEC.md`
> 涵蓋：§7 門檻層、Isolation Forest、融合、事件彙整、ETA
> 用途：實作 `detector.py`、`incidents.py` 時讀這份。

---

## 7. 偵測規格（對應題目 Task 2）

### 7.0 設計論點：門檻與 ML 的分工

題目對異常的定義本身就是門檻（例如 temp > 52 或 < 43）。如果只做門檻偵測，不需要 ML。所以本專案把偵測拆成兩層，各負責不同的事：

| 層 | 負責 | 不負責 |
|---|---|---|
| 門檻層（只用題目給定的門檻） | 已知的硬性限制：任一感測器突破異常門檻 | 值仍在正常範圍內、但行為異常的情況 |
| ML 層（Isolation Forest） | 門檻看不到的模式：凍結、多參數偏移、變異突增；以及突破門檻之前的早期偏離 | 不取代門檻，硬性限制仍由門檻層保證 |

規則：
1. 門檻層**只能**使用題目的門檻，**不得為特定故障寫專屬規則**（例如 flatline 規則、變異規則）。這些情況必須由 ML 層偵測，否則 ML 失去存在意義，消融比較也不公平。
2. 資料中的故障分兩組（見 `spec-data.md` §6.3）：`threshold_visible`（過熱、壓力突波、軸承磨損）與 `threshold_blind`（感測器卡死、多參數偏移、變異突增，設計上**完全不會**突破門檻）。
3. **誠實聲明**：`threshold_blind` 組在 threshold-only 下的 recall 於設計上為 0，這是構造結果，不是實驗發現。真正要驗證的是：ML 能否補上這些盲區、誤報是否可接受，以及對 `threshold_visible` 組能否比門檻更早發出警報（lead time）。報告必須揭露這一點。
4. 若實測顯示 ML 沒有帶來有意義的增益，如實報告並分析，不得為此修改資料生成器（見 `spec-eval-test.md` §10.2）。

### 7.1 函式簽名（給 Antigravity / Copilot 生成用）

```python
# preprocess.py
def load_and_clean(cfg: Config) -> tuple[pd.DataFrame, DataQuality]: ...
def build_features(df: pd.DataFrame, baseline: slice, cfg: Config) -> tuple[pd.DataFrame, Scaler]: ...

# detector.py
def threshold_check(df: pd.DataFrame, cfg: Config) -> pd.DataFrame:
    """回傳 breach_temp / breach_pressure / breach_vibration、hard_breach、rule_score（0 或 1）。只使用題目門檻。"""
def fit_iforest(features_baseline: pd.DataFrame, cfg: Config) -> IForestModel: ...
def iforest_scores(model: IForestModel, features: pd.DataFrame) -> pd.Series: ...
def fuse(rule: pd.DataFrame, iforest: pd.Series, cfg: Config) -> pd.DataFrame:
    """回傳 fused_score、is_alert、alert_type（BREACH / PATTERN / None）；依 cfg.detector.fusion 選 max 或 weighted。"""

# incidents.py
def build_incidents(df: pd.DataFrame, scored: pd.DataFrame, cfg: Config) -> list[Incident]: ...
def eta_to_breach(series: pd.Series, threshold: float, window: int, interval_min: float) -> float | None: ...

# online.py
class OnlineDetector:
    def __init__(self, model: IForestModel, scaler: Scaler, cfg: Config): ...
    def update(self, row: dict) -> list[Event]:
        """吃一筆新資料，回傳 0 個或多個事件：scored / incident_opened / incident_updated / incident_closed。
        只使用當下與過去的資料；暖機期與不可評分列回傳 scored=False。"""
```

### 7.2 門檻層
對每個感測器 `s`，設題目的異常門檻 `a_lo`（下）與 `a_hi`（上）：

```
breach_s(x) = x > a_hi 或 x < a_lo        （嚴格不等號；vibration 沒有下門檻，只判斷上側）
hard_breach = 任一感測器 breach
rule_score  = 1.0 若 hard_breach，否則 0.0
```

沒有灰色地帶分數、沒有 flatline 規則、沒有變異規則。正常範圍 `normal_range` 不參與偵測，只用於資料生成與測試。

### 7.3 Isolation Forest 層
- 只用 baseline 區段的特徵 fit（novelty detection），`n_estimators = 200`，`random_state = seed`。
- 原始分數 `raw = -score_samples(X)`。
- 校準：`q50`、`q99` 取自 baseline 區段的 raw 分佈：
  `if_score = clip((raw - q50) / (2 * (q99 - q50)), 0, 1)`；baseline 的 99 百分位對應 0.5。
- 防呆：`q99 == q50` 時退化為除以極小值並記錄警告。

### 7.4 融合與警報類型

預設 `fusion: max`：

```
rule_component = hard_breach_floor 若 hard_breach，否則 0
fused      = max(rule_component, if_score)
is_alert   = fused >= alert_threshold
alert_type = BREACH 若 hard_breach；否則 PATTERN（僅當 is_alert）；非警報為 None
```

- 警報只有兩種類型：**BREACH**（突破題目門檻，已違反硬性限制）與 **PATTERN**（只有 ML 判定異常：行為模式異常或早期徵兆）。**沒有 INFO / WARNING / CRITICAL 等級，也沒有依分數切分的切點**；`fused` 分數保留作為「有多不像正常」的程度。
- 唯一需要調的門檻是 `alert_threshold`，在開發用 seeds 上依「每 100 筆正常資料的誤報事件數 ≤ 2」決定。
- `pattern_escalate_rows`（預設 0 = 關閉）：> 0 時，PATTERN 警報連續超過該筆數，事件類型升級為 BREACH 等級並標記 `escalated: true`（例如感測器卡死持續太久）。
- `fusion: weighted` 只用於消融：`fused = w_rule × rule_score + w_iforest × if_score`，再套用 `hard_breach_floor`。

### 7.5 事件（incident）彙整
- 相鄰警報列間隔 ≤ `incident_gap` 就合併為同一事件，避免告警疲勞。
- 事件欄位：

| 欄位 | 說明 |
|---|---|
| incident_id | `INC-0001` 起算 |
| start / end / n_rows | 時間範圍與長度 |
| peak_score | 事件內最大融合分數 |
| alert_type / escalated | 事件內有任一列 BREACH 則為 BREACH；否則為 PATTERN；若被 `pattern_escalate_rows` 升級則 `escalated = true` |
| has_hard_breach | 事件內是否有任何一列突破題目門檻 |
| contributions | 各感測器貢獻占比 `share_s`（定義見下） |
| affected_sensors | `share_s ≥ affected_share` 的感測器清單 |
| dominant_sensor | 若 `has_hard_breach`，限定在有突破的感測器中取 `share_s` 最大者；否則取全部中最大者 |
| fault_hint | 事後啟發式分類（見下） |
| eta_minutes | 預計幾分鐘後突破異常門檻；無上升趨勢或已突破則為 `null` |

**貢獻占比**：`c_s = 事件內各列 max(|z_s|, |rstd_s|, |delta_s|) 的平均`（標準化特徵，每個值先 clip 到 6），`share_s = c_s / Σ c`。

**fault_hint 判斷順序**（只用於 SOP 檢索與建議；**不得影響 `is_alert` 或 `alert_type`，也不得讀取 `label` / `fault_type`**）
1. 事件內「三個感測器的 `rstd_raw` 皆小於 `flatline_eps`」的列占比 ≥ 80% → `sensor_stuck`
2. 無 hard_breach，且任一感測器的事件內平均 rstd z 分數 ≥ `burst_rstd_z` → `variance_burst`
3. 無 hard_breach，且 `affected_sensors` 有 ≥ 2 個 → `multi_drift`
4. 有 hard_breach：dominant 為 temp → `overheat`；pressure → `pressure_spike`；vibration → `bearing_wear`
5. 其他 → `unknown`

> 偵測（是否異常）由 ML 與門檻決定；fault_hint 只是在偵測之後幫 Agent 選 SOP。這個分工要在簡報與 Q&A 中說清楚。

**ETA（預測性告警）**
- 取事件起點前 `trend_window` 筆，對 dominant 感測器做線性迴歸；斜率 > 0、該感測器有上門檻、且目前值 < 異常上門檻時
  `eta = (threshold - current) / slope × interval_minutes`，否則為 `null`。
- 對 `threshold_visible` 的漂移型事件，這能在突破前給出預警；對尚未突破的 `multi_drift` 也可能給出 ETA。
- 驗收範例：從 50°C 起、每分鐘 +0.5°C，門檻 52 → ETA = 4.0 分鐘（容許 ±0.05）。

### 7.6 即時模式（OnlineDetector）

- `OnlineDetector` 維護最近 `rolling_window` 筆的 buffer 與事件狀態機；scaler、Isolation Forest、`q50` / `q99` 在 baseline 區段 fit 後**凍結**。
- `stream` 先用 baseline 區段建立模型，再從 baseline 之後逐筆重播。暖機期與不可評分列回傳 `scored = False`，不產生警報。
- **事件狀態機**：出現警報列 → 立刻開啟事件並輸出（分數、主要感測器、ETA、範本建議）；連續 `incident_gap + 1` 筆非警報 → 關閉事件。因此「事件關閉」通知比實際結束晚 `incident_gap + 1` 筆。事件開啟時的 `fault_hint` 只能用已看到的資料，事件持續時以 `incident_updated` 更新，關閉時給最終值。
- **批次一致性（T-STR-01）**：同一份資料用 `OnlineDetector` 逐筆處理，所得的 `fused_score`、`is_alert`、事件起訖與關閉時的最終事件欄位，必須與批次路徑相同（浮點誤差 1e-9 內）。
- **延遲**：記錄每筆處理耗時（p50 / p95，不含 LLM）。LLM 建議非同步產生，不阻塞逐筆處理。
- **因果性**：偵測路徑不得使用任何未來資料；這是即時模式成立的前提，由 T-PRE-05 與 T-STR-01 共同保證。
