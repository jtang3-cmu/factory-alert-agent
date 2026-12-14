# D4 執行報告

## 完成範圍

- **穩健度**：seeds 0–19（與調參用的 100–109 分開）各跑一次，計算 fused row F1 的平均與標準差。
- **消融**：threshold-only、IF-only、max 融合、weighted 融合、移除 rolling 特徵、移除 hard-breach floor，共六種。
- **Ollama advisor 實測**：本機 `qwen2.5:7b`（RTX 4060 GPU），以 `make prompts`（`scripts/compare_prompts.py`）執行。
- **Prompt 版本比較**：`advisor_v1/v2/v3` 用同一組固定 10 個事件比較，結果在 `outputs/prompt_comparison.json`。
- **兩輪 AI code review**：Codex 兩輪內部 review，加上 Claude Code 交叉 review，紀錄在 `docs/code_review/`。
- **覆蓋率 ≥ 80%**：目前 96.6%。

D4 的實作先由 Codex 完成，再由 Claude Code 交叉審查並修正，見「Code review」一節。

## 測試與品質檢查

| 項目 | 結果 |
|---|---:|
| pytest | 60 passed |
| 整體覆蓋率 | 96.6% |
| Ruff lint / format check | 通過（26 個檔案） |
| mypy | 通過（12 個 source files） |

## 穩健度（seeds 0–19）

| 指標 | 數值 | 目標 |
|---|---:|---:|
| Fused row F1 平均 | 0.743 | 0.75 |
| Fused row F1 標準差 | 0.030 | ≤ 0.08 |
| 最低 / 最高 | 0.679 / 0.785 | — |

標準差達標；平均 F1 略低於 0.75 目標。

## 消融（seed 42）

| 方法 | Precision | Recall | F1 | 事件偵測率 | False incidents / 100 正常列 |
|---|---:|---:|---:|---:|---:|
| Threshold only | 1.000 | 0.286 | 0.444 | 0.500 | 0.000 |
| IF only | 0.667 | 0.457 | 0.542 | 0.750 | 2.909 |
| Fused（max，預設） | 0.755 | 0.705 | 0.729 | 0.917 | 2.909 |
| Fused（weighted） | 0.755 | 0.705 | 0.729 | 0.917 | 2.909 |
| 移除 rolling 特徵 | 0.821 | 0.524 | 0.640 | 0.833 | 2.182 |
| 移除 hard-breach floor | 0.667 | 0.457 | 0.542 | 0.750 | 2.909 |

判讀：

- **融合有效**：F1 0.729，高於只用門檻（0.444）和只用 IF（0.542）。
- **Rolling 特徵很重要**：移除後 recall 從 0.705 降到 0.524。
- **Hard-breach floor 是門檻層能觸發警報的關鍵**：移除後結果與 IF-only 完全相同。
- **Weighted 與 max 相同**：weighted 的門檻在開發 seeds 上重新調整為 0.253（max 為 0.507）。調整後兩者在這份資料上結果一致，融合方式不影響結果。
- **誤報率未達標**：fused 的 false incidents 為 2.909 / 100，高於 2 / 100 目標。開發集上調參時有符合限制，seed 42 上沒有。

## Prompt 版本比較（`qwen2.5:7b`，固定 10 個事件）

| 版本 | JSON 合法率 | 第一次就合法 | 平均嘗試次數 | Schema 合法率 | SOP 引用正確率 |
|---|---:|---:|---:|---:|---:|
| advisor_v1 | 1.00 | 1.00 | 1.0 | 1.00 | 1.00 |
| advisor_v2 | 1.00 | 1.00 | 1.0 | 1.00 | 1.00 |
| advisor_v3 | 1.00 | 1.00 | 1.0 | 1.00 | 1.00 |

三個版本的自動指標都滿分，無法區分好壞。另外從 `prompt_comparison.json` 的建議內容檢查，三者有以下差異：

| 版本 | 未引用任何 SOP | 混入簡體字 | 緊急程度留英文 | 平均建議數 |
|---|---:|---:|---:|---:|
| advisor_v1 | 2/10 | 3/10 | 9/10 | 3.7 |
| advisor_v2 | 0/10 | 2/10 | 6/10 | 3.9 |
| advisor_v3 | 0/10 | 1/10 | 3/10 | 2.5 |

「混入簡體字」以無法用 Big5（cp950）編碼的字元判斷，是粗略的估計。上表為一次性檢查結果，沒有寫進 `outputs/`。

**人工選擇：保留 advisor_v2**，已設為 `config.yaml` 的 `agent.prompt_path` 預設值。理由：每次都引用 SOP、建議最完整（平均 3.9 項）；v1 緊急程度多半留英文且有 2 次未引用 SOP，v3 過於精簡（平均 2.5 項）。

各版本的數值 `human_score` 仍保留為 pending，沒有自行填分；目前只有版本選擇，沒有逐項評分。

## Code review

| 輪次 | 審查者 | 紀錄 |
|---|---|---|
| Round One | Codex | `docs/code_review/round1_codex.md` |
| Round Two | Codex | `docs/code_review/round2_codex.md` |
| 交叉 review | Claude Code | `docs/code_review/cross_review_claude.md` |

交叉 review 發現並修正 6 項：

1. **LLM 回傳非物件 JSON 會讓程式中斷**：違反 AGENTS.md 規則 6。現在會重試後退回範本。
2. **Weighted 消融沿用 max 的門檻**：導致 IF 永遠無法觸發警報。現在改為在開發 seeds 上重新調整門檻。
3. **Prompt 比較沒有提供感測器資料給模型**：現在改用與 Agent 相同的工具資料。
4. **JSON 合法率把重試成功也算成合法**：現在另外記錄第一次就合法的比率與嘗試次數。
5. **Codex 把 D3 報告改成錯誤內容**：誤稱沒有 Rich、並刪除實測數字。已從 git 還原原本的報告。
6. **實測比較需要修改共用設定**：新增 `make prompts`，只在比較時啟用 Ollama，`detect` 與 CI 不受影響。

## 尚待完成

- **Prompt 逐項人工評分**：已選定 v2，但 `human_score` 數值尚未填寫。
- **AI 使用紀錄**：`docs/spec/spec-ai-usage.md` 不在專案中，因此 `docs/ai_usage_log.csv` 尚未建立。
- **CI 綠燈**：需要推上 GitHub 後確認。
- **`results.json`、正式報告與簡報**：屬 D5 範圍。D4 數值目前在 `outputs/evaluation.json` 與 `outputs/prompt_comparison.json`。

## 主要輸出

- `outputs/evaluation.json`：方法比較、穩健度、消融。CI 中 prompt 比較為 skipped。
- `outputs/prompt_comparison.json`：Ollama 實測的 prompt 比較。
- `outputs/test_results.json`、`outputs/coverage.json`、`outputs/junit.xml`
- `docs/code_review/`
