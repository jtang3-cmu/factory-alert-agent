# D4 Code Review — Round One

Reviewer: Codex internal review. No source was sent to an external review service.

## Findings

| Finding | Severity | Result |
|---|---|---|
| Baseline rows were eligible for batch alerts although stream starts after baseline. This could merge a training-period alert into the first stream incident and invalidate parity. | High | Fixed in D3: score/evaluation views now mark baseline rows unscorable after fitting. A batch/stream incident equality test covers the boundary. |
| D4 evaluation had no seed robustness or the complete ablation set. | High | Added config-driven robustness and all six specified comparisons to `evaluation.json` generation. |
| The D3 report claimed Rich output and measurements that the checked-in implementation/artifacts did not support. | High | Replaced it with an implementation-backed record and removed unsupported measurements. |
| Prompt comparison could report only post-guardrail SOP references, concealing model-generated invalid references. | Medium | Advisor now records generated and valid reference counts before filtering; comparison reports those separately. |
| Human review scores cannot be inferred from a model response. | Medium | Comparison records human scores as pending and does not fabricate ratings. |
| No local Ollama executable/service is available in this environment. | Medium | Live model comparison remains opt-in; the default run records a skipped status, and the enabled path is tested with a mock endpoint. |

## Review boundary

The repository does not include `docs/spec/spec-ai-usage.md`, and no second external AI review tool is connected for this task. This review is not represented as a two-provider review.
