# Smart Factory Alert Agent

### Technical Report · 感測異常偵測、事件管理與維護建議

**專案版本 0.1.0**　|　**Seed 42**　|　**產出時間 2026-12-15T16:32:54.755283+00:00**

## 任務與端到端工作流

本專案將設備感測資料轉成可追蹤的異常事件與維護建議。輸入為時間序列讀值（溫度、壓力、振動）；系統負責資料清理、因果式特徵計算、異常評分、事件彙整、SOP 檢索與工單輸出。合成資料包含 500 筆讀值、105 筆異常及 6 種故障情境，涵蓋門檻可見與門檻盲區。

**Workflow**　感測資料 → 前處理與 rolling 特徵 → 題目門檻 + Isolation Forest → BREACH / PATTERN → incident 彙整 → 工具查詢、SOP 建議與工單 → CLI / stream / `results.json`。

![System architecture](figures/architecture.png){ width=45% }

資料處理採前向補值並標記無法評分的列；特徵只讀取當下與過去資料。Scaler 與 Isolation Forest 僅在 baseline 區段 fit。標籤只供評估使用，不進入偵測路徑。

## 模型與告警設計

| 元件 | 設計 |
|---|---|
| 題目門檻 | 僅套用規格給定的感測器上下限；命中硬門檻即為 BREACH。 |
| Isolation Forest | 200 棵樹；baseline 校準異常分數，補捉門檻內的多變量模式。 |
| 融合 | `max` 融合，告警門檻 0.507；警報類型僅有 BREACH / PATTERN。 |
| Agent | 固定流程執行讀值、感測器統計與 SOP 搜尋；advisor 使用模板或可選的本機 Ollama。建議不會更改偵測分數或警報類型。 |

`fault_hint` 是事後啟發式，只用於 SOP 檢索與建議；不影響 `is_alert` 或警報類型。批次與逐列串流共用同一組因果特徵和評分邏輯。


ewpage

## 評估結果與 Demo

| 方法 | Precision | Recall | F1 | FPR |
|---|---:|---:|---:|---:|
| 題目門檻 | 1.000 | 0.286 | 0.444 | 0.000 |
| Isolation Forest | 0.667 | 0.457 | 0.542 | 0.061 |
| 融合 | 0.755 | 0.705 | 0.729 | 0.061 |

融合模型的事件偵測率為 0.917（11 / 12），平均延遲 1.0 列；誤報事件率為每百筆正常資料 2.909 件。門檻盲區的 threshold-only recall 為 0.000，這是資料設計使然；融合 recall 為 0.724。Seeds 0–19 的 F1 平均值 / 標準差為 0.743 / 0.030。

![Method comparison](figures/metrics_compare.png){ width=45% } ![Fault-level recall](figures/per_fault_recall.png){ width=45% }

### Demo 畫面

以下畫面取自專案 demo 動畫；完整逐列重播可執行 `make demo`。結果顯示融合 F1 0.729，串流與批次一致性為 **True**。
以下畫面展示本機故障注入測試站。使用者可選擇故障訊號並編輯感測輸入，再逐筆送入專案 OnlineDetector；警報類型與 SOP 建議來自即時偵測和 Agent 流程，故障模式不會直接強制觸發警報。
![Fault injection test station](figures/demo_screenshot.png){ width=45% }

## Agent、品質與適用範圍

Agent 彙整 19 個事件並建立 6 張工單。串流每列延遲 p50 / p95 為 25.14 / 33.46 ms（不含 LLM）。測試 85 / 85 通過，覆蓋率 91.93%。資料為程式生成，異常比例與盲區設計不代表真實產線分布；部署前需以現場資料重新校準門檻、驗證漂移，並整合設備通訊與 MES。


ewpage

## AI 工具使用與治理

開發與審查紀錄共 12 筆，涵蓋 **Claude (web, Free plan; user reported)、Codex (OpenAI)、Ollama (Qwen2.5:7b)**；使用階段包括 agent、data、detector、docs、preprocess、review、spec、tests。Claude 網頁版免費方案用於規格撰寫與方法討論（依使用者提供）；Codex 協助資料處理、偵測、Agent、測試與報告實作；Claude Code 用於交叉審查；本機 Ollama 用於 advisor prompt 比較。AI 協助草擬與檢查，工程決策、整合和輸出核對由人工負責。

| 項目 | 可核實紀錄 |
|---|---|
| AI 協作紀錄 | 12 筆；任務與成果詳見 `docs/ai_usage_log.csv`。 |
| Code review | 第一輪記錄 6 項，修正 1 項；第二輪仍列 3 項待處理。 |
| 方案佐證 | Claude 網頁版免費方案為使用者提供資訊；未留存方案截圖，故未標記為已驗證。 |
| Prompt 比較 | completed；自動 schema / SOP 檢核有紀錄，人工評分仍待完成。 |

AI 輸出只作建議草稿。偵測器保有分數與警報類型的唯一決定權；SOP 引用受知識庫清單限制，Advisor 失敗時回退至模板。AI 使用細節及佐證路徑記錄於 CSV 與審查文件。

## 重現方式

在專案指定的 Python 環境執行 `make setup`、`make all`；單獨重播 demo 使用 `make demo`。本報告中的量化結果均取自 `outputs/results.json`。資料版本由 seed 42 與設定雜湊 `7a8f9556c142d3df9ce8256bbb2742c49080c64f` 標識。