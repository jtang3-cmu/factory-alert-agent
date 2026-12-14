# D1 審視任務（給 coding agent 使用，spec v1.2）

> 把這份檔案連同 `AGENTS.md` 交給你的 coding agent（Antigravity 或 Copilot，免費方案）。
> **這一輪只審視、不修改程式。**審視完成後把報告給我確認，再進入修正。

## 背景
D1 的範圍是：repo 骨架、`config.yaml`、`AGENTS.md`、CI 骨架、`generator.py`、`preprocess.py`、對應測試、AI 使用紀錄。spec 在 D1 完成後經過 v1.1 與 v1.2 兩次修改，需要確認現有程式是否符合最新版。

請先閱讀：`AGENTS.md`、`SPEC.md`、`docs/spec/spec-data.md`、`docs/spec/spec-eval-test.md` §11（T-CFG、T-GEN、T-PRE）、`CHANGES.md`。

## 輸出
建立 `docs/d1_review.md`，用繁體中文，每個檢查項一列：

| ID | 檢查項 | 結果（符合 / 不符 / 無法判斷） | 證據（檔案:行號或指令輸出） | 建議修法 | 優先級（P0 必改 / P1 建議 / P2 可選） |
|---|---|---|---|---|---|

最後附：
1. P0 項目清單（依建議修正順序）。
2. 受影響的測試與需要重新產生的產物（資料、`data_quality.json`、截圖）。
3. 你不確定、需要我決定的事項。

規則：只能依據實際讀到的程式與指令輸出下結論；看不到就寫「無法判斷」，不要猜。

---

## A. `config.yaml`
| ID | 檢查項 |
|---|---|
| A1 | `faults` 為 6 類：overheat 2、pressure_spike 2、bearing_wear 2、sensor_stuck 2、multi_drift 2、variance_burst 2 |
| A2 | 有 `fault_groups`：`threshold_visible` = [overheat, pressure_spike, bearing_wear]；`threshold_blind` = [sensor_stuck, multi_drift, variance_burst] |
| A3 | `data.min_event_gap: 15` 存在，且程式讀取它（不是寫死在程式裡） |
| A4 | `data.baseline_rows`、`missing_rate`、`error_code_rate`、`error_code` 存在 |
| A5 | `preprocess.rolling_window: 5`、`ffill_limit: 3` 存在 |
| A6 | `detector` 區塊（若 D1 已建立）：有 `fusion`、`hard_breach_floor`、`flatline_eps`、`burst_rstd_z`、`affected_share`、`pattern_escalate_rows`；**沒有** `rule_weight`、`iforest_weight`、`severity` |
| A7 | `agent` 區塊（若已建立）：有 `ticket_alert_types`、`async_advice`；**沒有** `ticket_min_severity` |
| A8 | 有 `eval.event_tolerance_rows: 3` |
| A9 | config 用 pydantic 驗證，缺欄位、型別錯、範圍不合理會拋出清楚錯誤（T-CFG-01） |
| A10 | 程式中沒有應該在 config 裡的魔術數字（例如 15、120、5、0.025） |

建議指令：`grep -rnE "\b(15|120|0\.025|0\.006)\b" src/`

## B. `generator.py`
| ID | 檢查項 |
|---|---|
| B1 | 有 6 類故障的注入，包含 `variance_burst`：三個感測器在正常範圍內快速來回擺盪，長度 10–12，全段標 abnormal |
| B2 | 事件總數 = config 的 12 個；放不下時**拋出明確錯誤**，不靜默減少 |
| B3 | 事件互不重疊，間隔 ≥ `min_event_gap`，全部在 baseline 區段之後 |
| B4 | `threshold_blind` 組每一列、每個感測器都**嚴格不超過**題目異常門檻 |
| B5 | `threshold_visible` 組每個事件至少一列突破門檻 |
| B6 | `sensor_stuck` 區段三個感測器完全凍結（std = 0） |
| B7 | `variance_burst` 的值全在 normal range 內，且 rolling std 平均 ≥ 2 倍 baseline 的 rolling std 平均 |
| B8 | `fault_type` 只標在 `label == abnormal` 的列；合法值含 `variance_burst` |
| B9 | 相同 seed 產生完全相同資料；使用傳入 seed 建立的 `numpy.random.Generator`，沒有全域 `np.random.seed` |
| B10 | baseline 區段無異常、無缺失、無錯誤碼 |
| B11 | 異常列比例約 20%（實測值記錄下來） |
| B12 | 缺失與錯誤碼注入不落在 baseline 區段 |

建議指令：`grep -rn "np.random.seed\|random.seed" src/`

## C. `preprocess.py`（v1.2 重點：因果性）
| ID | 檢查項 |
|---|---|
| C1 | **沒有任何線性內插**：`grep -rn "interpolate" src/` 應無結果 |
| C2 | **沒有置中 window**：`grep -rn "center=True" src/` 應無結果；所有 rolling 為 trailing |
| C3 | 補值只用 forward-fill，最多 `ffill_limit` 筆；補不了的列標為 `unscorable` |
| C4 | 暖機期（前 `rolling_window − 1` 筆）與 `delta` 無法計算的第 1 筆標為 `unscorable` |
| C5 | 特徵共 9 維：`z_*`、`rstd_*`、`delta_*`（各 3 個感測器），皆以 baseline 統計量標準化 |
| C6 | 另外保留未標準化的 `rstd_raw_*`，且**不在** IF 特徵矩陣內 |
| C7 | scaler 只用 baseline 區段（**扣除暖機期**，約 116 筆）fit |
| C8 | 特徵計算不讀取 `label` 或 `fault_type` |
| C9 | 可評分列的特徵矩陣無 NaN / inf |
| C10 | 實際測一次因果性：改動第 k 筆之後的資料，第 k 筆及之前的特徵不變（對應 T-PRE-05） |
| C11 | 批次路徑與未來的串流路徑可共用同一個特徵函式（沒有「只能一次處理整份資料」的寫法，例如用 `df.mean()` 當標準化參數而不是儲存起來的 scaler） |

## D. `data_quality.json`
| ID | 檢查項 |
|---|---|
| D1 | 含：總列數、各欄缺失筆數、錯誤碼筆數、補值筆數、無法補值筆數、**不可評分（unscorable）列數** |
| D2 | **沒有** `filled_by_interp` 欄位 |
| D3 | `fault_counts` 含 `variance_burst`；有各組（threshold_visible / threshold_blind）的筆數與比例 |
| D4 | 缺失與補值數量與注入紀錄一致 |

## E. 測試（對照 `spec-eval-test.md` §11）
| ID | 檢查項 |
|---|---|
| E1 | T-CFG-01、T-GEN-01～10、T-PRE-01～05 皆已實作，且測試名稱可對應到 ID |
| E2 | T-GEN-02 對照新 config 的事件數；T-GEN-06 讀取 `min_event_gap` |
| E3 | T-GEN-08 是針對整個 `threshold_blind` 組的性質測試，不只 multi_drift |
| E4 | T-PRE-04 驗證「ffill 不超過 limit、超過者保持 NaN、無內插」 |
| E5 | T-PRE-05（因果性）存在且會失敗於故意加入未來資料的實作（請用一個暫時的錯誤實作驗證測試真的會抓到，驗證後還原） |
| E6 | `pytest` 全數通過；列出覆蓋率 |

## F. 專案層級
| ID | 檢查項 |
|---|---|
| F1 | `AGENTS.md` 為 v1.2 版（含規則 11–15） |
| F2 | `ruff check` 與 `mypy` 可執行且無錯誤 |
| F3 | CI（GitHub Actions）能跑 lint + test |
| F4 | `Makefile` 有 `setup`、`data`、`test`、`all`；`make data` 可執行 |
| F5 | `requirements.txt` 無付費服務或需 API 金鑰的套件 |
| F6 | `docs/ai_usage_log.csv` 欄位與 `spec-ai-usage.md` §14 一致，且 D1 已有紀錄；紀錄中只有免費工具 |
| F7 | `docs/screenshots_free_plans/` 有各工具免費方案截圖 |
| F8 | 資料生成與前處理的每個函式都有型別標註與 docstring |

---

## 審視完成後（等我確認再做）
1. 依優先級修正：先 P0，再 P1。
2. 每修一項就跑對應測試；全部修完後執行 `make data && make test`。
3. 重新產生 `data/sensor_data.csv`、`outputs/data_quality.json`，並**重做 D1 的截圖**（舊資料已作廢）。
4. 把這次審視與修正記進 `docs/ai_usage_log.csv`（只記免費工具）。

## 不要做的事
- 不要為了讓測試通過而放寬測試或修改驗收標準；如果覺得 spec 不合理，列在「需要我決定的事項」。
- 不要新增 D2 以後的功能（detector、agent、report）。
- 不要修改 `docs/spec/` 與 `AGENTS.md`；它們是需求來源。
