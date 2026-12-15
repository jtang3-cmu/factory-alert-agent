# Fault injection test station

From the repository root, start the local backend:

```powershell
python scripts/run_demo_server.py
```

The launcher uses the repository `.venv` when the selected Python is missing project dependencies. If no environment is available, run `make setup` once and retry.

Open `http://127.0.0.1:8000/demo/`. Choose one of the six fault patterns, edit the displayed signal value, then start a run. Use **處理下一筆** for manual row-by-row scoring or **即時播放** for a timed stream. Each run fits the detector on the configured fault-free baseline, preprocesses the injected signal causally, and sends each row through the existing `OnlineDetector`. When an incident opens, the test station uses the project's SOP lookup and `TemplateAdvisor` to show the suggested checks and actions.

The selected fault mode only prepares sensor values. It does not force an alert, alert type, `fault_hint`, or SOP. A mode that produces no alert will finish with a visible **NO ALERT** result. Test station runs do not write tickets or modify pipeline outputs. Signal defaults and playback delay are in the `demo` section of `config.yaml`; all submitted values are validated against the configured sensor ranges and thresholds.
