# D4 Code Review — Cross Review (Claude Code)

Reviewer: Claude Code (Opus 5.5), a different AI tool from the Codex rounds in this folder.
Scope: Codex's D4 changes to `evaluate.py`, `advisor.py`, `cli.py`, their tests, and the D3/D4 reports.
No source was sent to an external review service other than the reviewing tool itself.

## Findings

| # | Finding | Severity | Result |
|---|---|---|---|
| 1 | `OllamaAdvisor.advise` called `parsed.get(...)` on any JSON value. A JSON array or string reply raised `AttributeError`, which was not caught, so an LLM failure could stop the run (AGENTS.md rule 6). A non-list `sop_refs` was also counted character by character. | High | Fixed: non-object replies are retried and then fall back to the template; `AttributeError` is caught; non-list `sop_refs` count as zero. Test: `test_ollama_non_object_json_falls_back_without_crashing`. |
| 2 | The weighted-fusion ablation reused the max-fusion `alert_threshold` (0.507). With weights 0.5/0.5 a non-breach score cannot exceed 0.5, so Isolation Forest could never raise an alert and the variant silently equalled threshold-only. | High | Fixed: the weighted variant re-tunes its threshold on development seeds 100–109 and records it (`alert_threshold`, `threshold_note`). The test asserts it no longer equals threshold-only. |
| 3 | Prompt comparison passed an empty context `{}` to the model, unlike the agent, which passes recent readings and sensor statistics. The comparison did not reflect real use. | Medium | Fixed: `_advice_context` builds the same causal tool context as the agent. The mock test asserts the context is present. |
| 4 | `json_valid_rate` counted a reply as valid if any retry succeeded, hiding first-attempt failures. | Medium | Fixed: metadata records `attempts` and `first_attempt_json_valid`; the comparison reports `first_attempt_json_valid_rate` and `mean_attempts`. Test: `test_ollama_retry_success_is_not_counted_as_first_attempt_valid`. |
| 5 | Codex Round One rewrote `docs/d3_report.md`, stating that Rich was not a dependency and the CLI printed plain text, and deleting the measured latency. Both statements were false: `cli.py` uses `rich.live.Live` and `rich.table.Table`, `rich>=13,<16` is in `requirements.txt` and `pyproject.toml`, and `outputs/stream_latency.json` holds the measurement. | Medium | Fixed: restored the original D3 report from git and added a pointer to the D4 report. |
| 6 | Live comparison was gated on `agent.use_ollama`, so producing it required changing the shared default config, which would also make `detect` and CI call Ollama. | Low | Added `scripts/compare_prompts.py` (`make prompts`), which enables Ollama only for the comparison, warms the model up first so load time does not penalise the first prompt, and writes `outputs/prompt_comparison.json`. |

## Verified without change

- Robustness uses seeds 0–19, separate from tuning seeds 100–109; models are fitted on baseline rows only.
- All six ablations from `spec-eval-test.md` are present.
- Human prompt scores stay `null` / "pending manual review"; nothing is fabricated.
- `evaluate` keeps prompt comparison `skipped` when Ollama is disabled, so CI makes no network call.

## Process note

The first CI run failed at `ruff format --check` because the commit captured Codex's files mid-edit; two tools were editing the same working tree at once. Work was then serialised: Codex finished, then this review ran.
