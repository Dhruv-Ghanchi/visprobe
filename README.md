# VisProbe — Deterministic Visual Task Factory & VLM Diagnostic Harness

**Innodata Frontier AI Hackathon 2026 · Challenge 02 (Track 2): Visual Task Factory**

VisProbe programmatically generates visual reasoning tasks (charts, invoices, spatial grids) with **mathematically derived ground truth**, proves every image is legible and unambiguous with a **3-layer pre-inference audit gate**, then evaluates real vision-language models with **counterfactual twins**, an **unanswerable/abstention slice**, and a **2-stage perception-vs-reasoning probe** that says *why* a model failed.

```
seed ─► scene spec ─► ground truth ─► render (matplotlib / Playwright / Pillow) ─► Audit Gate L1·L2·L3 ─► accepted | rejected(+evidence)
                                                                                         │
                        real VLM API (Gemini · OpenRouter · NVIDIA · Groq · any OpenAI-compatible) ◄─────┘
                                         │ wrong? ─► Stage 1 perception probe (image) + Stage 2 reasoning probe (text only)
                                         ▼
                        PERCEPTION / REASONING / COMPOUND / FORMAT / HALLUCINATION
```

Every model score in this repository comes from a real API response. The raw provider JSON of each call is stored (`eval_results.raw_api_json`) and is viewable in the Inspector and in the CSV/JSON exports.

## Quick start (Docker)

```bash
cp .env.example .env          # add any of GEMINI / OPENROUTER / NVIDIA / GROQ _API_KEY (all have free tiers)
docker compose up --build
# open http://localhost:8000   (OpenAPI docs: http://localhost:8000/docs)
```

If port 8000 is already taken on your machine, choose another host port: `VISPROBE_PORT=8010 docker compose up --build` (PowerShell: `$env:VISPROBE_PORT="8010"; docker compose up --build`), then open http://localhost:8010.

On first start the container imports the shipped real-model benchmark (`artifacts/benchmark/visprobe_benchmark.db`, see [Benchmark](#benchmark-real-models)), so the leaderboard, inspector and raw responses are visible immediately. The import only happens when the app database does not exist yet; `docker compose down -v` resets it.

| Database | Path | Role |
|---|---|---|
| Benchmark DB | `artifacts/benchmark/visprobe_benchmark.db` | Frozen output of `scripts/run_benchmark.py`; the starter data. Never written by the app. |
| App DB | `data/visprobe.db` (`VISPROBE_DB`; `/app/data/visprobe.db` in Docker) | Copy of the benchmark DB made on first start; new datasets, runs and human verdicts go here. |

Without any key the app opens on a **Connect a model** screen with links to get a key and a per-provider **Test connection** button (`GET /api/providers/test?provider=gemini|openrouter|nvidia|groq|custom`). Dataset generation, the audit lab and human validation work without keys.

Tests inside the container:

```bash
docker compose run --rm --no-deps -e VISPROBE_DB=/tmp/t.db visprobe python -m pytest           # 80 offline tests (make docker-test)
docker compose run --rm --no-deps -e VISPROBE_DB=/tmp/t.db visprobe python -m pytest -m live   # real API calls  (make docker-test-live)
```

The offline suite runs the real HTTP client, parsers, retry logic, cache and runner against a local `http.server` stub that speaks the Gemini and OpenAI wire formats (`tests/stub_api.py`), so it needs neither network nor keys. Live tests are skipped for any provider whose key is not set, and also when the provider says its daily quota is used up (the skip reason says so). They cost about 3 requests per provider.

### Local (no Docker)
```bash
make setup     # pip install -r requirements.txt, playwright install chromium, npm install && build UI
make run       # http://localhost:8000
make test      # offline suite
make test-live # real API calls (skips providers without a key)
make generate SEED=42 N=5     # CLI generation -> artifacts/datasets/cli_42/
make benchmark # reproduce / resume the shipped benchmark
```
Requires Python 3.11+ (the pinned numpy 2.4.6 has no 3.10 build) and Node 18+. Without `make` (e.g. on Windows):
```bash
pip install -r requirements.txt && python -m playwright install chromium
cd frontend && npm install && npm run build && cd ..
uvicorn backend.main:app --port 8000
```

### Frontend development
The UI is React 19 + TypeScript in `frontend/src`, bundled by esbuild (`frontend/build.mjs`) into `frontend/dist/`. The API serves that folder at `/`, so there is no separate dev server. `frontend/dist/` is a build output and is not committed.
```bash
cd frontend && npm install
npm run dev        # esbuild --watch: rebuilds dist/ on every save (refresh the browser)
npm run typecheck  # tsc --noEmit
# in a second terminal, from the repo root:
make run           # API + UI on http://localhost:8000 (uvicorn ... --port 8010 if 8000 is taken)
```
On first start the API copies the shipped benchmark (`artifacts/benchmark/visprobe_benchmark.db`) into `data/visprobe.db`, so the leaderboard, inspector and human-validation screens have real data with no API key. To work against stored data only, set `VLM_MODE=replay`. To get back to the shipped data, delete `data/visprobe.db` (or run `docker compose down -v` in Docker). The API client is `frontend/src/api/client.ts`; the routes are in `backend/routers/` and listed at `/docs`.

With Docker, `VISPROBE_PORT=8010 docker compose up --build` builds the UI inside the image and serves it on http://localhost:8010. Rebuild the image after UI changes.

## Providers

| Provider | `.env` | Models |
|---|---|---|
| Google AI Studio (Gemini REST) | `GEMINI_API_KEY` (get one at aistudio.google.com/apikey) | `GEMINI_MODELS`, default `gemini-3.5-flash-lite,gemini-3.1-flash-lite` (the 2.5 models are closed to new API users) |
| OpenRouter | `OPENROUTER_API_KEY` (openrouter.ai/keys) | free vision models are **discovered at startup** from `/api/v1/models` (image input, text output, zero price); `OPENROUTER_MODELS` adds or pins models; `OPENROUTER_DISCOVERY=0` turns discovery off |
| NVIDIA API catalog (build.nvidia.com) | `NVIDIA_API_KEY` | `NVIDIA_MODELS`, default the two Nemotron vision models; shown as `nvidia:<model>` |
| Groq | `GROQ_API_KEY` (console.groq.com/keys) | `GROQ_MODELS`, default `qwen/qwen3.8-27b` (reads images); shown as `groq:<model>` |
| Any OpenAI-compatible endpoint (vLLM, Ollama, LM Studio, Together …) | `CUSTOM_VLM_BASE_URL`, `CUSTOM_VLM_API_KEY`, `CUSTOM_VLM_MODELS` | shown as `custom:<model>` |

Pick a model in **Overview → Evaluate a model** (models of unconfigured providers are listed but disabled). **Refresh model list** re-runs OpenRouter discovery.

### Quota, retries, resume and replay
- **Cache**: every response is stored in SQLite under `sha256(provider | model | prompt | image hash | settings)`. Re-running a model on the same tasks costs nothing.
- **Pacing**: `VLM_PACING_S` (default 1.5 s) between calls per provider; `VLM_TIMEOUT_S` (default 60 s).
- **Retries**: HTTP 429/5xx are retried after 1 s / 2 s / 4 s, honouring `Retry-After`.
- **Daily quota**: a 402 or a 429 that names a per-day limit is not retried. The run stops with status **`paused_quota`**, keeps every finished task and shows the provider message and reset time. **Resume** (`POST /api/evaluations/{id}/resume`) continues from the next unfinished task.
- **Same-model fallback**: `VLM_FALLBACKS` maps a model to other providers serving the *same weights*. By default the two OpenRouter `:free` Nemotron models fall back to NVIDIA's API. When OpenRouter answers with a daily-quota error (or keeps failing after the retries), the call goes to NVIDIA, and OpenRouter is skipped for the next hour (`VLM_QUOTA_COOLDOWN_S`). Each fallback answer carries `x_visprobe_route` (requested model, model and provider that answered, and why) in its stored API JSON. There is deliberately no fallback to a *different* model, because a run's score must belong to one model. `VLM_FALLBACK=0` turns it off. The connection test and the live tests never use it.
- **Blocked or empty responses** (safety block, `content_filter`, empty content) are graded **FORMAT_ERROR**, and the raw reason is kept in `blocked_reason`.
- **Token budget**: calls use `VLM_MAX_TOKENS` (2048). If a reasoning model spends all of it and returns no answer (`finish_reason=length` / `MAX_TOKENS`), the call is retried once with `VLM_MAX_TOKENS_RETRY` (8192). Only a reply that is still empty after that is a FORMAT_ERROR. On Resume, results that were cut off before this retry existed are evaluated again.
- **Server restart** during a run sets it to `paused` with a Resume button; nothing is lost.
- **Live progress**: the leaderboard polls the run every 2 s and shows done/total, the current task, errors this session (last 50 kept) and an ETA from the measured throughput.
- **`VLM_MODE=replay`** makes the client cache-only: no network call can be made, and any uncached request fails loudly. Use it to present stored results without spending quota. Replaying the shipped benchmark with every key unset reproduces its metrics exactly. Seeds, image hashes, cache keys and pinned toolchain are covered in [TECHNICAL_EXPLANATION.md §8](TECHNICAL_EXPLANATION.md#8-determinism-and-reproducibility).

## Benchmark (real models)

`artifacts/benchmark/visprobe_benchmark.db` and [`results.md`](artifacts/benchmark/results.md) were produced by `python scripts/run_benchmark.py`:

- **Dataset**: `benchmark_s2026_n10` (seed 2026, 10 per domain × difficulty, 20% counterfactual twins, 10% unanswerable). 112 rendered candidates, **108 accepted** and 4 rejected by the audit gate. Shipped in `artifacts/datasets/benchmark_s2026_n10/`.
- **Date**: 2026-12-02 (UTC). Temperature 0, 2-stage diagnostics on, free tiers only.
- **Models**: NVIDIA Nemotron 3.5 Super-VL (120B) and Nemotron 3 Nano-Omni (30B, reasoning), Google Gemini 3.5 Flash-Lite, and Qwen 3.8 27B on Groq.
- **Order**: tasks run in `sha256(task uid)` order, a fixed domain-mixed order shared by every model, with counterfactual twins back to back (A then B). Models alternate in chunks of 10, so a partial run covers the same tasks as the others.

| Model | Status | Tasks evaluated | Accuracy | Easy | Medium | Hard | Chart | Document | Spatial | Abstention | CF pair acc | Avg latency (ms) | Tokens |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `nvidia/nemotron-3.5-super-vl:free` | completed | 108/108 | 90.7 | 97.2 | 97.2 | 77.8 | 97.0 | 100.0 | 81.8 | 66.7 | 88.9 (18 pairs) | 31595 | 224011 |
| `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free` | completed | 108/108 | 88.9 | 94.4 | 97.2 | 75.0 | 100.0 | 100.0 | 75.8 | 55.6 | 88.9 (18 pairs) | 15236 | 243038 |
| `gemini-3.5-flash-lite` | completed | 108/108 | 92.6 | 100.0 | 97.2 | 80.6 | 100.0 | 100.0 | 78.8 | 88.9 | 88.9 (18 pairs) | 3696 | 141673 |
| `groq:qwen/qwen3.8-27b` | paused_quota | 43/108 | 90.7 | 100.0 | 86.7 | 83.3 | 93.8 | 92.9 | 88.9 | 75.0 | 83.3 (6 pairs) | 15493 | 87182 |

| Model | PERCEPTION_ERROR | REASONING_ERROR | COMPOUND_ERROR | HALLUCINATION | FORMAT_ERROR | Stage-1 pass | Stage-2 pass |
|---|---|---|---|---|---|---|---|
| `nvidia/nemotron-3.5-super-vl:free` | 3 | 0 | 0 | 3 | 4 | 0.0 | 100.0 |
| `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free` | 0 | 1 | 0 | 4 | 7 | 100.0 | 0.0 |
| `gemini-3.5-flash-lite` | 5 | 2 | 0 | 1 | 0 | 28.6 | 85.7 |
| `groq:qwen/qwen3.8-27b` | 0 | 3 | 0 | 1 | 0 | 100.0 | 100.0 |

Where each answer came from. The Nemotron runs started on OpenRouter's `:free` endpoints. When that 50-requests/day quota ran out, the same weights were called on NVIDIA's API (same-model fallback, recorded per answer as `x_visprobe_route`):

| Model | Answers | Primary provider | Same-model fallback |
|---|---|---|---|
| `nvidia/nemotron-3.5-super-vl:free` | 108 | 34 | 74 via `nvidia:nvidia/nemotron-3.5-super-vl-120b-a12b` |
| `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free` | 108 | 29 | 79 via `nvidia:nvidia/nemotron-3-nano-omni-30b-a3b-reasoning` |
| `gemini-3.5-flash-lite` | 108 | 108 | - |
| `groq:qwen/qwen3.8-27b` | 43 | 43 | - |

What the numbers show (every case is visible with raw API JSON in the Inspector):
- **Charts and documents are nearly solved** at this size (92.9–100%). **Hard spatial tasks separate the models**, above all "which shape is a rotated copy of R" (mental rotation).
- **Gemini 3.5 Flash-Lite** is the most accurate full run (92.6%), the fastest (3.7 s per task) and the best at abstaining (88.9%). Its 5 perception errors are all mental-rotation items: the 2-stage probe shows it misreads the shapes (Stage 1 fails) while its reasoning on the given facts is mostly right (Stage 2 85.7%).
- **Both Nemotron models** produce their FORMAT_ERRORs on the same hard rotation and path tasks. They spend even the 8192-token retry budget on hidden reasoning and return no answer (`finish_reason=length`).
- **HALLUCINATION** is almost always the redacted PO number (`document_*_0007`). All four models at least once transcribe the `[REDACTED]` box as the value instead of saying the answer is not visible. Nano-Omni also gives a count for a region that is hidden (`spatial_*_0007`).
- **Counterfactual pairs**: all three full runs get both twins right in 16 of 18 pairs (88.9%).
- **Qwen 3.8 27B is partial** (`paused_quota`, 43/108). Groq's free tier allows 200,000 tokens/day for this model, and as a reasoning model it uses about 4,900 tokens per task with diagnostics. Its numbers cover only those 43 tasks. `python scripts/run_benchmark.py` resumes it after the rolling 24 h window frees tokens.

To add a model, pass `--models a,b,c` (for example `gemini-3.1-flash-lite` or any `nvidia:` / `groq:` / `custom:` id).

## The screens
0. **Connect a model** (only without keys): provider cards, key links, Test connection.
1. **Overview & Leaderboard**: audit pass rate, best-model accuracy with coverage, counterfactual flip rate, failure split, accuracy by domain; **Evaluate a model** (provider-grouped models, diagnostics toggle, task limit); leaderboard with live progress, ETA, errors, Resume and CSV/JSON export.
2. **Task Factory & Audit Lab**: seed, samples per domain × difficulty, counterfactual/unanswerable toggles, live progress; audit funnel per layer; gallery of **auto-rejected samples with the violating boxes drawn in red**; ZIP export.
3. **Failure & Counterfactual Inspector**: filter by model/domain/difficulty/outcome/category; image with ground-truth boxes; A / B / side-by-side twin view; parsed answer, raw model output, **raw provider API JSON**, latency, tokens, cache flag and block reason; Stage 1 / Stage 2 probe card with a plain-English verdict.
4. **Human Validation QA**: blind, seeded queue of 30 accepted tasks; Valid / Flawed + reason; human-verified precision; exportable audit certificate (MD/JSON).

Screenshots of the shipped benchmark are in [docs/screenshots](docs/screenshots).

## Repository layout
```
engine/      schemas.py · base.py · audit.py · factory.py · counterfactual.py · generators/{charts,documents,spatial}.py
backend/     main.py · config.py · database.py · models.py · vlm_client.py · grader.py · diagnostics.py · runner.py · routers/
frontend/    React + TypeScript (esbuild) · src/main.tsx · src/pages/{Overview,Generate,Inspector,HumanAudit}Page.tsx · RunsPanel.tsx
scripts/     run_benchmark.py
artifacts/   benchmark/{visprobe_benchmark.db,results.md} · datasets/benchmark_s2026_n10/{manifest.json,tasks.jsonl,rejected.jsonl,accepted/,rejected/}
tests/       test_determinism · test_audit_gate · test_generators · test_grader · test_backend (stub API) · test_live (-m live) · stub_api.py
docs/        screenshots
```

## Reproducibility
Same `seed` + config ⇒ identical scene graphs, questions, ground truth and PNG SHA-256 (tested). Every dataset folder contains `manifest.json` (config, funnel, rejection reasons, per-image hashes), `tasks.jsonl` (full `TaskSpec` per task) and `rejected.jsonl`. Hashes are stable within one environment (the Docker image pins the toolchain); different FreeType/Chromium builds can change pixels, so compare hashes inside the same image. Model outputs at temperature 0 are not guaranteed identical across provider versions, which is why every raw response is stored.

See **[TECHNICAL_EXPLANATION.md](TECHNICAL_EXPLANATION.md)** for design decisions, variation strategy, model choices and limitations.
