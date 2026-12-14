# D4 Code Review — Round Two

Reviewer: Codex internal follow-up review after applying Round One fixes.

## Verification

- Robustness evaluation uses the configured seed range and reports each seed's fused F1 plus mean and population standard deviation.
- Ablations include threshold-only, IF-only, max fusion, weighted fusion, removal of rolling features, and removal of the hard-breach floor. IF models are fitted on baseline rows only.
- Prompt comparison uses the same configured incident sample for each configured prompt version. JSON syntax validity and raw SOP-reference validity are measured separately; human scores remain pending.
- Disabled Ollama mode makes no network request. The enabled path retains detector-owned alert types and only permits SOP IDs returned by retrieval.
- D3 report claims unsupported by the repository were removed.

## Remaining items

- Live Ollama output and human prompt ratings remain pending because Ollama is not installed/enabled.
- A second external AI provider review remains pending; no external review was requested or performed.
- `results.json` and rendered reports/slides belong to D5; current D4 measurements are written to `outputs/evaluation.json` for later assembly.
