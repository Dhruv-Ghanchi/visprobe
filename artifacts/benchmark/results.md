# VisProbe benchmark - real model results

* Dataset: `benchmark_s2026_n10` - `python -m engine.factory --seed 2026 --n 10` -> 108 audited tasks (4 rejected by the auditor)
* Evaluated: 2026-12-02 .. 2026-12-02 (UTC), temperature 0, 2-stage diagnostics on
* Task order: sha256(task uid), counterfactual twins back to back (A then B) - a fixed, domain-mixed order shared by every model
* Every number below is computed from stored API responses (`eval_results.raw_api_json`).

| Model | Status | Tasks evaluated | Accuracy | Easy | Medium | Hard | Chart | Document | Spatial | Abstention | CF pair acc | Avg latency (ms) | Tokens |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `nvidia/nemotron-3.5-super-vl:free` | completed | 108/108 | 90.7 | 97.2 | 97.2 | 77.8 | 97.0 | 100.0 | 81.8 | 66.7 | 88.9 (18 pairs) | 31595 | 224011 |
| `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free` | completed | 108/108 | 88.9 | 94.4 | 97.2 | 75.0 | 100.0 | 100.0 | 75.8 | 55.6 | 88.9 (18 pairs) | 15236 | 243038 |
| `gemini-3.5-flash-lite` | completed | 108/108 | 92.6 | 100.0 | 97.2 | 80.6 | 100.0 | 100.0 | 78.8 | 88.9 | 88.9 (18 pairs) | 3696 | 141673 |
| `groq:qwen/qwen3.8-27b` | paused_quota | 43/108 | 90.7 | 100.0 | 86.7 | 83.3 | 93.8 | 92.9 | 88.9 | 75.0 | 83.3 (6 pairs) | 15493 | 87182 |

Accuracies are percentages over the tasks evaluated so far.

## Failure attribution

| Model | PERCEPTION_ERROR | REASONING_ERROR | COMPOUND_ERROR | HALLUCINATION | FORMAT_ERROR | Stage-1 pass | Stage-2 pass |
|---|---|---|---|---|---|---|---|
| `nvidia/nemotron-3.5-super-vl:free` | 3 | 0 | 0 | 3 | 4 | 0.0 | 100.0 |
| `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free` | 0 | 1 | 0 | 4 | 7 | 100.0 | 0.0 |
| `gemini-3.5-flash-lite` | 5 | 2 | 0 | 1 | 0 | 28.6 | 85.7 |
| `groq:qwen/qwen3.8-27b` | 0 | 3 | 0 | 1 | 0 | 100.0 | 100.0 |

## Served by

Answers per provider. A Nemotron run first asks OpenRouter (`:free`); when that daily quota is used up the same weights are called on NVIDIA's API (`x_visprobe_route` in the stored JSON names the model and provider that answered).

| Model | Answers | Primary provider | Same-model fallback |
|---|---|---|---|
| `nvidia/nemotron-3.5-super-vl:free` | 108 | 34 | 74 via `nvidia:nvidia/nemotron-3.5-super-vl-120b-a12b` |
| `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free` | 108 | 29 | 79 via `nvidia:nvidia/nemotron-3-nano-omni-30b-a3b-reasoning` |
| `gemini-3.5-flash-lite` | 108 | 108 | - |
| `groq:qwen/qwen3.8-27b` | 43 | 43 | - |
