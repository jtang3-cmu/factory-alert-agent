# Smart Factory Alert Agent

## 任務與系統

本專案以模擬設備資料示範門檻與 Isolation Forest 融合偵測，再將告警彙整成 incident，由固定流程工具查詢讀值、SOP 與工單。前處理和偵測只使用當下與過去資料；模型只在 baseline 區段 fit。

## 資料與方法

資料含 500 列，其中 105 列為異常；共涵蓋 6 類 fault。門檻可見組有 3 類，盲區組有 3 類。缺值 28 格，錯誤碼 7 筆，未補值 0 筆；4 列不評分。

偵測使用 200 棵樹、融合方式 `max`、告警門檻 0.507。Threshold layer 只檢查題目門檻；PATTERN 表示只有 ML 判定異常。`fault_hint` 僅供事後 SOP 檢索與建議。

![System architecture](figures/architecture.png){ width=45% } ![Sensor readings](figures/timeseries.png){ width=45% }

## 評估結果

| 方法 | Precision | Recall | F1 | FPR |
|---|---:|---:|---:|---:|
| 題目門檻 | 1.000 | 0.286 | 0.444 | 0.000 |
| Isolation Forest | 0.667 | 0.457 | 0.542 | 0.061 |
| 融合 | 0.755 | 0.705 | 0.729 | 0.061 |

融合事件偵測率 0.917；平均延遲 1.0 列；每百筆正常資料的誤報事件 2.909 件。門檻盲區組的 threshold-only recall 為 0.000，這是資料設計使然，不是模型成果；融合盲區 recall 為 0.724。

| Fault | Recall | Mean delay (rows) | Lead time median (rows) |
|---|---:|---:|---:|
| overheat | 0.524 | 5.0 | 0.0 |
| pressure_spike | 1.000 | 0.0 | 0.0 |
| bearing_wear | 0.750 | 1.5 | 2.0 |
| sensor_stuck | 0.000 | -2.0 | 不適用 |
| multi_drift | 1.000 | 0.0 | 不適用 |
| variance_burst | 1.000 | 0.0 | 不適用 |

![Method comparison](figures/metrics_compare.png){ width=45% } ![Fault-level recall](figures/per_fault_recall.png){ width=45% }

穩健度使用 seeds 0 至 19：F1 平均 0.743，標準差 0.030。驗收目標：融合 F1 >= 0.75、事件偵測率 >= 0.9、誤報事件 <= 2.0 件/百筆正常資料、穩健度標準差 <= 0.08。

| 消融方法 | F1 | Event detection rate |
|---|---:|---:|
| threshold_only | 0.444 | 0.500 |
| if_only | 0.542 | 0.750 |
| fused_max | 0.729 | 0.917 |
| fused_weighted | 0.729 | 0.917 |
| without_rolling_features | 0.640 | 0.833 |
| without_hard_breach_floor | 0.542 | 0.750 |

## Agent、串流與品質

Agent 產生 19 個 incidents 與 6 張工單；建議來源：{'template': 19, 'ollama': 0}。串流與批次事件一致：True；每列延遲 p50/p95 為 63.13/84.66 ms（不含 LLM）。

測試通過 72/72，覆蓋率 92.22%。混淆矩陣如下：

![Streaming scores](figures/scores.png){ width=45% } ![Fused confusion matrix](figures/confusion.png){ width=45% }

## AI 工具與限制

使用工具：Claude Code (Opus 5.5), Codex (OpenAI), Ollama (Qwen2.5:7b)。AI 使用紀錄有 12 筆；實際投入時間 未記錄；不用 AI 的時間估計 未記錄。節省比例 無法計算。免費方案證據：尚未提供。

Prompt 比較狀態：completed；逐項人工評分尚待完成。資料為程式生成，事件難度與盲區為刻意設計；上線前仍需以現場資料重新校準，並驗證 MQTT/OPC-UA、MES 與 edge 部署流程。

## 重現方式

執行 `make setup` 後使用 `make all`。設定與輸出檔案清單見 `config.yaml`、`outputs/results.json`；若未產生 PDF，請以瀏覽器開啟 HTML 並列印。