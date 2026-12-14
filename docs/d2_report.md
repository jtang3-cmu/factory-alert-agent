# D2 執行報告

## 完成範圍

- 完成 `detector.py`：題目門檻檢查、baseline-only Isolation Forest、IF 分數校準與分數融合，並保存／載入模型。
- 完成 `incidents.py`：警報彙整、感測器貢獻、事後 `fault_hint` 與 ETA。
- 完成 `evaluate.py`：threshold-only、IF-only、fused 的列層級與事件層級評估，以及以開發 seeds 調整警報門檻。
- 完成 `factory-alert detect/evaluate` CLI 與 Makefile targets。`detect` 已產生 20 個事件，輸出位於 `outputs/`。
- 增加 D2 對應測試，涵蓋 T-DET-01–09、T-INC-01–03、T-EVL-01–03，另含 CLI 整合測試。

## 測試與品質檢查

| 項目 | 結果 |
|---|---:|
| pytest | 35 passed |
| 整體覆蓋率 | 97% |
| Ruff lint | 通過 |
| Ruff format check | 通過（15 個檔案） |
| mypy | 通過（8 個 source files） |
| CLI detect | 完成，輸出 20 個 incidents |

## 門檻調整

只使用開發 seeds 100–109 選擇 `alert_threshold`，以 pooled row F1 最大化，並限制 false incident rate 不高於每 100 筆正常資料 2 件。選出的門檻為 **0.5066455915278846**（`config.yaml` 以 YAML 精度保存）。開發集 pooled row F1 為 **0.7573**；35 個 false incidents / 3,911 筆正常資料，換算 **0.895 件/100 筆**。最終 seed 42 未用於調參。

## Seed 42 實際結果

| 方法 | Precision | Recall | F1 | FPR | 事件偵測率 | False incidents / 100 正常列 |
|---|---:|---:|---:|---:|---:|---:|
| Threshold only | 1.000 | 0.286 | 0.444 | 0.000 | 0.500（6/12） | 0.000 |
| IF only | 0.658 | 0.457 | 0.539 | 0.063 | 0.750（9/12） | 2.302 |
| Fused | 0.747 | 0.705 | 0.725 | 0.063 | 0.917（11/12） | 2.302 |

Fused 的 `threshold_visible` recall 為 **0.681**，`threshold_blind` recall 為 **0.724**。Threshold-only 的 blind recall 為 0，符合資料設計：blind fault 沒有題目門檻突破。Fused 對各 fault 的 recall：overheat 0.524、pressure_spike 1.000、bearing_wear 0.750、sensor_stuck 0.000、multi_drift 1.000、variance_burst 1.000。

## 目標差距

- Fused row F1 **0.725**，低於規格目標 **0.75**。
- `threshold_visible` recall **0.681**，低於 **0.85**；`threshold_blind` recall **0.724**，達到 **0.70** 目標。
- Fused 整體事件偵測率 **0.917**，達到 **0.90** 目標。D2 的輸出未計算分組事件偵測率，因此不對盲故障事件偵測率作結論。
- Fused false incident rate **2.302/100**，略高於 **2/100** 目標。
- Fused 相較 threshold-only 與 IF-only 的 row F1 都較高（0.725 vs 0.444、0.539）。
- 目前只完成 seed 42 demo 評估及開發 seeds 100–109 調參；D2 範圍不含 seeds 0–19 穩健度實驗。

## 規格決策

`AGENTS.md` 將 BREACH 定義為事件內有題目門檻突破；detector spec 同時要求持續 PATTERN 可升級至 BREACH 等級。依使用者確認，持續 PATTERN 仍保留 `alert_type=PATTERN`，並以 `escalated=true` 記錄升級狀態；只有實際門檻突破才標記 BREACH。未更改 `docs/spec/` 或 `AGENTS.md`。

## 主要輸出

- `outputs/detections.csv`
- `outputs/incidents.json`
- `outputs/iforest_model.joblib`
- `outputs/evaluation.json`
- `outputs/test_results.json`、`outputs/coverage.json`、`outputs/junit.xml`

D2 未包含 OnlineDetector、Agent/advisor、報告模組，以及多 seed 穩健度與 ablation；這些項目留待後續任務。


## 更正（D4 後補記）

D2 執行時，批次偵測沒有把 baseline 區段（前 120 筆，用於訓練模型）標為不評分。因此訓練期間產生了一個 PATTERN 事件（2024-06-03 20:27，分數 0.649），並被算進事件數與評估。後續已修正為 baseline 區段不評分、不產生警報，與串流模式（從 baseline 之後開始）一致。

修正後，上文以下數字改變。「更正後」數值取自 `outputs/evaluation.json` 與 `outputs/incidents.json`：

| 項目 | D2 原記載 | 更正後 |
|---|---:|---:|
| `detect` 事件數 | 20 | 19 |
| IF only precision | 0.658 | 0.667 |
| IF only F1 | 0.539 | 0.542 |
| IF only FPR | 0.063 | 0.061 |
| IF only false incidents / 100 正常列 | 2.302 | 2.909 |
| Fused precision | 0.747 | 0.755 |
| Fused F1 | 0.725 | 0.729 |
| Fused FPR | 0.063 | 0.061 |
| Fused false incidents / 100 正常列 | 2.302 | 2.909 |
| 開發集 pooled row F1 | 0.7573 | 0.7632 |
| 開發集 false incidents / 正常列 | 35 / 3,911 | 23 / 2,751 |
| 開發集 false incidents / 100 正常列 | 0.895 | 0.836 |

說明：

- 未列出的數字不變，包括 threshold-only 全部指標、事件偵測率、fused recall、分組與各故障 recall、`alert_threshold`。
- False incidents / 100 正常列上升，主要是因為排除 baseline 後分母（可評分的正常列）變小，不代表偵測變差。
- 目標差距一節的結論不變：fused F1 仍低於 0.75，false incident rate 仍高於 2/100。
