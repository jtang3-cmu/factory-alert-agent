# Smart Factory Alert Agent

工廠感測資料異常告警示範：使用題目門檻與 Isolation Forest 偵測異常，彙整事件後建立告警、工單和報告。整個流程可在本機、Docker 或 Codespaces 執行；LLM advisor 可選用本機 Ollama，未啟用時使用範本建議。

## Quickstart

```bash
make setup
make all
```

完成後可查看 `outputs/results.json`、`outputs/report.md`、`outputs/report.html`、`outputs/slides_input.json`、`outputs/slides_outline.md` 與 `docs/assets/demo.gif`。若環境未安裝 PDF 引擎，請以瀏覽器開啟 HTML 並使用列印功能輸出 PDF。

![CLI pipeline preview](docs/assets/demo.gif)

## Pipeline

```mermaid
flowchart LR
    A[感測資料] --> B[因果前處理]
    B --> C[門檻與 Isolation Forest]
    C --> D[事件彙整]
    D --> E[Agent 工具與建議]
    E --> F[告警、工單與串流重播]
    F --> G[results.json]
    G --> H[報告、圖表與簡報輸入]
```

## Local test station

Run `python scripts/run_demo_server.py` from the repository root, then open `http://127.0.0.1:8000/demo/`. See the [test station notes](demo/README.md) for the available fault patterns.

報告、圖表和簡報中的量化資料都從 `outputs/results.json` 取得。原始 CSV 的標籤只用於評估與圖表標註，不參與偵測。模型與 scaler 僅使用 baseline 區段 fit。

## 執行方式

- Python 3.11：`make setup` 後執行 `make all`。
- Docker：`docker compose up --build`，輸出會掛載到本機 `outputs/` 與 `deliverables/`。
- Codespaces：以此 repository 建立 Codespace，等待容器建立後執行 `make all`。
- Ollama：可用 `docker compose --profile llm up ollama` 啟動服務；未啟動時 Agent 會使用範本 advisor。

PDF 輸出需要 Pandoc 與可用的 PDF engine。沒有 PDF engine 時，HTML 報告仍會產生，可在瀏覽器中列印成 PDF。
