# AI 使用紀錄與工具規格

> 屬於 Smart Factory Alert Agent 專案｜總覽與索引：`SPEC.md`
> 涵蓋：§14 紀錄、§15 免費合規、§16 提示詞範本
> 用途：實作 `ai_log.py` 並管理 AI 工具使用時讀這份（佔 60% 配分）。

---

## 14. AI 使用紀錄規格（60% 配分）

### 14.1 `docs/ai_usage_log.csv` 欄位

| 欄位 | 說明 |
|---|---|
| date | `YYYY-MM-DD` |
| tool | 工具名稱與模型（例如 `Google Antigravity (Gemini Flash)`） |
| free_plan_verified | `yes`，且 `evidence_path` 指向方案頁截圖 |
| stage | `spec` / `data` / `preprocess` / `detector` / `agent` / `cli` / `tests` / `review` / `docs` / `slides` |
| task | 一句話 |
| prompt_summary | prompt 摘要（完整內容另存檔時填路徑） |
| outcome | 採用 / 部分採用 / 捨棄 |
| manual_changes | 你手動改了什麼、為什麼 |
| minutes_with_ai | 實際花費分鐘 |
| minutes_estimated_without_ai | 估計不用 AI 需要的分鐘（自估） |
| evidence_path | 截圖或檔案路徑 |

### 14.2 規則
- 用 `python -m factory_agent.cli log-ai ...` 新增，降低記錄成本；格式錯誤會被拒絕（T-LOG-01）。
- **每個工具第一次使用時，截圖免費方案頁面**，存 `docs/screenshots_free_plans/`。
- 至少涵蓋 3 種以上工具與 6 個以上階段；至少 2 個「prompt 前後對照」案例（v1 → v2 → v3 的差異與結果）。
- 「採用 / 捨棄」都要記，能看出你有判斷力，而不是照單全收。
- 統計由 `ai_log.py` 產生並寫入 `results.json.ai_usage`；報告的 AI 章節不得手寫數字。

### 14.3 工具分工（建議）

| 階段 | 主要工具 | 備註 |
|---|---|---|
| 寫 spec、討論架構 | ChatGPT / Claude.ai 免費版 | 交叉比對兩邊的建議 |
| 生成程式、跨檔案修改 | Google Antigravity | 免費額度有限，大任務才用；小修改用補全 |
| 行內補全 | GitHub Copilot Free | |
| 本機 LLM（Agent 建議） | Ollama + Qwen2.5 / Llama 3.2 | 離線、資料不外流 |
| Code review | Copilot（選取段落）+ ChatGPT | 兩輪、兩個工具 |
| 報告整理與講稿 | NotebookLM | 輸入 `report.md`、`results.json`、AI 紀錄 |
| 簡報 | Gamma 免費版或 Canva 免費版 | Gamma 免費版點數有限，先備妥大綱再一次生成 |

> 免費方案內容會變動。開工第一天逐一確認各工具目前的免費額度與限制並截圖；任何工具若需要付費才能使用就不要列入。

---

## 15. 免費工具合規清單

**允許**：Python 與全部開源套件、Ollama 與開源模型、GitHub（公開 repo 的 Actions 與 Codespaces 免費額度）、各 AI 工具的免費方案、NotebookLM 免費版、Canva 免費版、Gamma 免費版、wkhtmltopdf / pandoc。
**不使用**：任何付費訂閱或需綁定信用卡才能用的功能、付費 API 金鑰、付費模型。
**合規證據**：`docs/screenshots_free_plans/` 每個工具一張；報告 AI 章節列出每個工具的方案名稱。

---

## 16. 各工具提示詞範本（可直接貼）

### 16.1 Antigravity / Copilot：生成模組
```
你是資深 ML 工程師。請閱讀 AGENTS.md 與 docs/spec/ 中對應模組的 spec-*.md，實作 src/factory_agent/<module>.py。
要求：
1. 嚴格遵守 spec-detector.md §7 的函式簽名與公式，所有參數從 config 讀取。
2. 型別標註、docstring（英文）、不得使用魔術數字。
3. 同時在 tests/test_<module>.py 中實作 spec-eval-test.md §11 中對應 ID 的測試。
4. 實作後列出你做的假設與 SPEC 中不明確的地方。
```

### 16.2 ChatGPT / Claude.ai：交叉 review
```
以下是 spec 的 spec-detector.md §7 與對應程式碼。請以資深審查者角度找出：
(1) 與 SPEC 不一致處 (2) 資料洩漏或隨機性問題 (3) 邊界條件 bug (4) 可讀性與重構建議。
每個問題請標示嚴重度（高/中/低）、位置、建議修法。不要重寫整份程式碼。
```

### 16.3 NotebookLM：報告檢查與講稿
```
來源：report.md、results.json、ai_usage_log.csv。
任務：(1) 檢查報告中的數字是否與 results.json 一致，列出不一致處；
(2) 以 15 分鐘簡報為目標，為每一頁產生 90 秒內的講稿；
(3) 列出面試官最可能追問的 10 個問題與依據資料的回答要點。
```

### 16.4 Gamma / Canva：簡報生成
```
請依下列大綱製作 12 頁簡報，風格簡潔、以圖表為主、每頁不超過 5 個重點。
圖表請使用我提供的圖片，不要自行改動數字。
（貼上 outputs/slides_outline.md 全文）
```

### 16.5 Ollama Advisor 系統提示詞（`prompts/advisor_v3.md` 初稿）
```
你是工廠設備維護助理。僅根據提供的事件資料與 SOP 條目回答。
輸出必須是符合下列 JSON schema 的單一 JSON 物件，不要有其他文字：
{"probable_cause": str, "actions": [str, ...], "urgency": str, "sop_refs": [str, ...], "confidence": 0~1}
規則：不得編造 SOP 編號；不確定時降低 confidence；建議須具體可執行。
```
