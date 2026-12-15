# 15 分鐘簡報講稿

簡報採 12 頁敘事：問題 → 資料 → 設計 → 結果 → Demo → AI 工作流 → 落地。不在投影片標示逐頁時間。量化結果取自 `outputs/results.json`。

## 01. Smart Factory Alert Agent

開場先用一句話定位：這是一個把原始感測訊號轉成維護人員可處理事件的端到端原型。接下來依序說明它面對的偵測難題、設計取捨、實際結果與目前限制。

## 02. 真正的難題：越界不等於異常全貌

先從問題而非模型開始。題目門檻能可靠指出明確越界，但有些訊號在單點上正常、合在時間序列或多個感測器後才異常。第二個問題是把逐列訊號整理成事件，讓告警可以被追蹤和處置。

## 03. 一條可追溯的資料到處置流程

沿著流程由左到右講解。標籤只用於評估；Scaler 與 Isolation Forest 只在 baseline fit。偵測器決定分數和 BREACH/PATTERN，Agent 與建議模型沒有權限改寫告警。

## 04. 資料規模與前處理品質

這是可重現的合成資料，不是現場抽樣。前向補值符合因果限制；無法可靠計分的列會保留為未評分。門檻可見和盲區兩組用來檢查 ML 是否補上門檻能力不足之處。

## 05. 融合偵測：保留可解釋性，補上模式能力

用圖形比較三種方法的 F1，再補充完整 precision、recall 和 FPR。融合結果 precision 0.755、recall 0.705、FPR 0.061。這是本次固定資料集上的評估，不代表已達成產線 SLA。

## 06. 不只看列分數：事件命中與故障差異

此頁先講事件指標，再看每類故障的 recall。門檻盲區的門檻 recall 為零是資料設計使然；sensor_stuck 是目前明確的弱項。多 seed 結果提供穩健度參考，但不能取代更豐富的現場資料驗證。

## 07. 從訊號到工單：Agent 的責任邊界

強調 Agent 的價值是把告警轉成交接資料和處置建議。它不是讓 LLM 決定設備是否異常；即使 advisor 失敗，仍回退到模板。

## 08. Demo：可操作的故障注入測試站

展示測試站畫面，說明如何選擇模式、調整訊號並逐筆送入。若現場演示，建議事先啟動 python scripts/run_demo_server.py。畫面是本機測試站，不連接真實設備。

## 09. 品質驗證：一致性、測試與延遲

這些結果顯示目前程式路徑有基本測試與串流一致性保障。延遲是本機測量，不含 LLM，不能視為部署環境的服務承諾。

## 10. AI 工具怎麼用：產生草稿，人做判斷

明確說明工具的用途與限制。記錄中的實際使用分鐘為空，免費方案佐證也沒有截圖，所以不宣稱節省了多少時間或已完成方案驗證。prompt 比較有自動 schema/SOP 檢核紀錄，人工評分仍待補。

## 11. 目前限制與落地前工作

把結果限制轉成落地順序：先取得現場資料、校準與監控，再做影子部署，最後才串接正式告警與維修工單。

## 12. 重點回顧｜程式、報告與 Demo

用融合模型 F1 和端到端流程兩點總結，然後提供 repository，方便查看程式、測試、demo 與報告。最後留時間回答問題。

## GitHub 原始碼與畫面

- 專案：[factory-alert-agent](https://github.com/jtang3-cmu/factory-alert-agent)
- 偵測與 Agent 程式：[src/factory_agent](https://github.com/jtang3-cmu/factory-alert-agent/tree/main/src/factory_agent)
- 簡報產生器：[build_presentation.py](https://github.com/jtang3-cmu/factory-alert-agent/blob/main/deliverables/build_presentation.py)
- Demo 說明：[demo/README.md](https://github.com/jtang3-cmu/factory-alert-agent/blob/main/demo/README.md)
- Demo 截圖：[demo_screenshot.png](https://github.com/jtang3-cmu/factory-alert-agent/blob/main/outputs/figures/demo_screenshot.png)
- 技術報告：[outputs/report.md](https://github.com/jtang3-cmu/factory-alert-agent/blob/main/outputs/report.md)
- AI 使用紀錄：[docs/ai_usage_log.csv](https://github.com/jtang3-cmu/factory-alert-agent/blob/main/docs/ai_usage_log.csv)

GitHub 網頁只會顯示已推送的版本。
