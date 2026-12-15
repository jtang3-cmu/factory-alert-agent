# Smart Factory Alert Agent

- 設備感測異常偵測、事件彙整與建議流程

![Smart Factory Alert Agent](figures/architecture.png)

講稿：介紹專案目標與偵測、建議的責任分工。

---
# 資料與前處理

- 資料列數：500
- 異常列：105
- 未評分列：4

![資料與前處理](figures/timeseries.png)

講稿：資料由固定 seed 產生；前處理只使用當下與過去資料。

---
# 偵測與 Agent 架構

- 題目門檻與 Isolation Forest 融合
- 固定流程工具呼叫與 SOP 建議

![偵測與 Agent 架構](figures/architecture.png)

講稿：門檻負責已知越界；Isolation Forest 補充整體模式偵測。

---
# 六類異常設計

- 門檻可見列數：47
- 門檻盲區列數：58

![六類異常設計](figures/timeseries.png)

講稿：盲區類別刻意維持在題目門檻內，檢驗 ML 的補充能力。

---
# 偵測方法比較

- Threshold F1：0.444
- IF F1：0.542
- Fused F1：0.729

![偵測方法比較](figures/metrics_compare.png)

講稿：列層級表現需與事件偵測率和誤報成本一起判讀。

---
# 事件層級與消融

- 事件偵測率：0.917
- 門檻盲區 recall：0.724
- 誤報事件率：2.909 / 100 正常列

![事件層級與消融](figures/per_fault_recall.png)

講稿：比較消融結果，說明 rolling 特徵和 hard-breach floor 的作用。

---
# Live demo

- 使用 make demo 逐列重播感測資料

![Live demo](figures/scores.png)

講稿：示範事件開啟、建議產生與 stream/batch 一致性。

---
# Incident 建議與工單

- 事件數：19
- 工單數：6
- Advisor prompt 狀態：completed

![Incident 建議與工單](figures/scores.png)

講稿：展示事件歸因、SOP、ETA 與 ticket 輸出。

---
# 品質保證

- 通過測試：85
- 覆蓋率：91.93%
- 批次與串流一致：True

![品質保證](figures/confusion.png)

講稿：列出測試、覆蓋率與批次/串流驗證狀況。

---
# AI 工具工作流

- 工具：Claude (web, Free plan; user reported), Codex (OpenAI), Ollama (Qwen2.5:7b)
- Prompt 比較狀態：completed

![AI 工具工作流](figures/architecture.png)

講稿：AI 工具使用時間如未記錄，明確說明資料缺口，不估填。

---
# 限制與上線藍圖

- 模擬資料需以現場資料重新校準
- 透過 MQTT/OPC-UA 串接設備資料

![限制與上線藍圖](figures/architecture.png)

講稿：說明合成資料的限制與上線所需的驗證工作。

---
# 總結與 Q&A

- 融合偵測、事件管理、工具建議與可重現評估

![總結與 Q&A](figures/metrics_compare.png)

講稿：回顧核心發現並回答問題。

---
