# D1 審視報告（SPEC v1.2）

審視依據：`AGENTS.md`、`SPEC.md`、`docs/spec/spec-data.md` §5–6、`docs/spec/spec-eval-test.md` §11、`CHANGES.md`、`D1_REVIEW.md`，以及目前程式與指令輸出。使用 Python 3.11.18。

本輪已依使用者授權修正 D1 的 config、資料生成、前處理、測試與品質骨架；下表記錄修正後狀態。沒有修改 `AGENTS.md` 或 `docs/spec/`。

| ID | 檢查項 | 結果 | 證據 | 建議修法 | 優先級 |
|---|---|---|---|---|---|
| A1 | 六類 faults 與指定事件數 | 符合 | `config.yaml:22-28` | — | — |
| A2 | fault_groups 設定正確 | 符合 | `config.yaml:29-31`；`config.py:121-125` 驗證分組不重疊且涵蓋全部故障 | — | — |
| A3 | min_event_gap 設定且程式讀取 | 符合 | `config.yaml:7`；`generator.py:37-54` | — | — |
| A4 | baseline 與缺失、錯誤碼參數 | 符合 | `config.yaml:6-11` | — | — |
| A5 | rolling_window 與 ffill_limit | 符合 | `config.yaml:34-36` | — | — |
| A6 | detector 使用 v1.2 欄位 | 符合 | `config.yaml:37-47`；舊 severity、rule_weight、iforest_weight 已移除 | — | — |
| A7 | agent 使用 v1.2 欄位 | 符合 | `config.yaml:48-54`；`ticket_min_severity` 已移除 | — | — |
| A8 | eval.event_tolerance_rows | 符合 | `config.yaml:55-56` | — | — |
| A9 | Pydantic 驗證缺欄位、型別、範圍 | 符合 | `config.py:27-128`；`tests/test_config.py` 的 T-CFG-01 | — | — |
| A10 | 可調參數皆由 config 提供 | 不符 | `generator.py:20-26,58-110` 仍有規格直接定義的常態分布、事件長度與注入範圍；`rg -n "\b(15|120|0\.025|0\.006)\b" src` 仍找到事件長度 15 | 規格的固定情境值是否也要移入 config 尚需決定；若要，先更新共用設定規格 | P1 |
| B1 | 六類故障含 variance_burst | 符合 | `generator.py:15-26,75-110`；T-GEN-09 | — | — |
| B2 | 依設定產生 12 個事件；空間不足明確失敗 | 符合 | `generator.py:29-47`；T-GEN-02、T-GEN-10 | — | — |
| B3 | 事件不重疊、間隔與 baseline 約束 | 符合 | `generator.py:29-54`；T-GEN-04、T-GEN-06 | — | — |
| B4 | threshold_blind 不突破題目門檻 | 符合 | `generator.py:88-110`；T-GEN-08 全組性質檢查 | — | — |
| B5 | threshold_visible 每個事件至少一次突破 | 符合 | `generator.py:79-87`；T-GEN-10 | — | — |
| B6 | sensor_stuck 每個事件三個感測器凍結 | 符合 | `generator.py:88-90`；T-GEN-07 逐事件檢查（排除注入的缺失與錯誤碼） | — | — |
| B7 | variance_burst 範圍及 rolling std 倍率 | 符合 | `generator.py:91-101`；T-GEN-09 逐事件、逐感測器檢查 | — | — |
| B8 | fault_type 僅標記異常列且含六類 | 符合 | `generator.py:103-110`；`preprocess.py:33-36` 驗證合法 fault_type | — | — |
| B9 | seeded Generator 可重現 | 符合 | `generator.py:121`；T-GEN-03 | — | — |
| B10 | baseline 無異常、缺失、錯誤碼 | 符合 | `generator.py:131-145`；T-GEN-04 | — | — |
| B11 | 異常列比例約 20% 並實測 | 符合 | `outputs/data_quality.json`：105/500 = 21%；`fault_counts` | — | — |
| B12 | 缺失與錯誤碼不落入 baseline | 符合 | `generator.py:131-145`；T-GEN-04 | — | — |
| C1 | 不使用線性內插 | 符合 | `preprocess.py:49-52` 只有 `ffill`；搜尋 `interpolate` 無結果 | — | — |
| C2 | 不用置中 window，rolling 為 trailing | 符合 | `preprocess.py:72-76`；搜尋 `center=True` 無結果 | — | — |
| C3 | 限量 forward-fill，未補值列標 unscorable | 符合 | `preprocess.py:49-59,98`；T-PRE-04 | — | — |
| C4 | 暖機及第一筆 delta 標 unscorable | 符合 | `preprocess.py:57-59`；T-PRE-05 | — | — |
| C5 | 9 維因果特徵以 baseline 統計量標準化 | 符合 | `preprocess.py:61-87`；T-PRE-02、T-PRE-03 | — | — |
| C6 | 保留 raw rolling std 且不納入 9 維特徵 | 符合 | `preprocess.py:87-97`；T-PRE-02 | — | — |
| C7 | scaler 僅用扣除暖機期的 baseline | 符合 | `preprocess.py:57-83`；T-PRE-03 | — | — |
| C8 | 特徵計算不讀 label/fault_type | 符合 | `preprocess.py:67-97` 特徵區段只引用感測值；標籤僅供 schema/品質摘要 | — | — |
| C9 | 可評分列特徵無 NaN/inf | 符合 | `preprocess.py:89-97`；T-PRE-02 | — | — |
| C10 | 未來資料改動不影響當下以前特徵 | 符合 | T-PRE-05 通過；另以暫時 `center=True` 變異執行時測試失敗，還原後通過 | — | — |
| C11 | 批次與串流共用特徵函式 | 無法判斷 | 目前沒有 `online.py` 或串流路徑 | D1 有因果批次函式；待串流實作後驗證共用與一致性 | P1 |
| D1 | data_quality 必要欄位 | 符合 | `preprocess.py:108-128`；`outputs/data_quality.json` | — | — |
| D2 | 不含 filled_by_interp | 符合 | `outputs/data_quality.json` 無此欄位 | — | — |
| D3 | fault_counts 含 variance_burst 與組別比例 | 符合 | `outputs/data_quality.json`：六類 fault_counts、兩組筆數與比例 | — | — |
| D4 | 缺失與補值數量一致 | 符合 | `outputs/data_quality.json` 每感測器 `imputed = missing + error − unresolved` | — | — |
| E1 | T-CFG-01、T-GEN-01～10、T-PRE-01～05 | 符合 | `tests/test_config.py`、`tests/test_generator.py`、`tests/test_preprocess.py` | — | — |
| E2 | 事件數與 spacing 測試採用新 config | 符合 | T-GEN-02、T-GEN-06；後者讀 `config.data.min_event_gap` | — | — |
| E3 | T-GEN-08 覆蓋整個 threshold_blind 組 | 符合 | `tests/test_generator.py:100-119` | — | — |
| E4 | T-PRE-04 驗證限量 ffill、殘留 NaN、unscorable | 符合 | `tests/test_preprocess.py:51-63` | — | — |
| E5 | T-PRE-05 能抓出未來資料洩漏 | 符合 | 正常實作下 T-PRE-05 通過；暫時改成置中 window 後，同一測試失敗（4 個歷史特徵不一致）；已還原 | — | — |
| E6 | 測試通過與覆蓋率 | 符合 | `scripts/run_tests.py`：17 passed；總覆蓋率 96.18%；`outputs/test_results.json` | — | — |
| F1 | AGENTS.md 為 v1.2 | 符合 | `AGENTS.md` 含規則 11–15 | — | — |
| F2 | Ruff 與 Mypy | 符合 | `ruff check src tests scripts`、`ruff format --check src tests scripts`、`mypy src` 均通過 | — | — |
| F3 | CI 跑 lint 與 test | 無法判斷 | `.github/workflows/ci.yml` 已設定 lint、format、mypy、make test、make data；尚無 GitHub 執行結果 | 首次 push 後確認 workflow 成功 | P1 |
| F4 | Makefile targets 與 make data | 無法判斷 | `Makefile` 有 setup/data/test/all；`scripts/generate_data.py` 執行成功；此 Windows 環境找不到 `make`/`gmake` | 在可用 GNU Make 環境或 CI 實跑 `make data`、`make test` | P1 |
| F5 | requirements 無付費/API-key 依賴 | 符合 | `requirements.txt` 僅 Python 開源資料、測試、lint、型別套件 | — | — |
| F6 | AI 使用紀錄及免費工具證明 | 不符 | `docs/ai_usage_log.csv` 不存在；本次環境無法驗證本次工具屬免費方案 | 由使用者確認可記錄的免費工具並提供方案證據後補登；不虛報免費方案 | P0 |
| F7 | 免費方案截圖 | 不符 | `docs/screenshots_free_plans/` 不存在 | 使用者選定並驗證免費工具後補齊方案截圖 | P1 |
| F8 | generator/preprocess 函式型別與 docstring | 符合 | `generator.py:29-136`、`preprocess.py:19-118`；Mypy 通過 | — | — |

## P0 項目

1. 補齊 `docs/ai_usage_log.csv` 的 D1 紀錄及免費方案佐證。這需要可核實的免費工具與證據；目前沒有自行填寫未驗證資料。

## 受影響測試與需重產產物

- 已更新並通過 T-CFG-01、T-GEN-01～10、T-PRE-01～05：共 17 個測試；總覆蓋率 96.18%。
- 已重產 `data/sensor_data.csv` 與 `outputs/data_quality.json`。資料共 500 列、105 列異常（21%）、4 列因暖機不可評分；品質摘要已含六類故障及兩組比例。
- 已產生 `outputs/test_results.json`、`outputs/coverage.json`、`outputs/junit.xml`。
- D1 截圖目前無法重做：repo 沒有截圖目錄，也沒有已驗證的免費工具方案畫面。

## 需要決定的事項

- `spec-data.md` 將常態分布與故障長度/範圍定為固定設計值，但 AGENTS 規定所有參數由 config 提供。是否要把這些規格常數也納入 `config.yaml`，需先更新規格契約；本輪保留其為規格定義常數。
- 請指定可用於 D1 AI 紀錄的免費工具方案及其截圖證據，才能完成 F6/F7。
- C11 需待 `online.py` 實作後，才可確認串流和批次共用特徵函式。
