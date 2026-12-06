# VisProbe — Technical Explanation

## 1. Goal
Static multimodal benchmarks leak into training data and only report an aggregate score. VisProbe is a *factory*: it generates fresh tasks on demand from a seed, proves each one is fair before any model sees it, and splits every failure into a root cause.

## 2. Ground truth first (validity)
Each generator has a pure-Python `build_scene(rng, difficulty)` that samples parameters **and computes the question, answer, evidence values and probe prompts** before any rendering library is touched. `render(scene)` only draws. `tests/test_determinism.py::test_det03_*` monkeypatches matplotlib, Pillow and Playwright to raise and proves ground truth still exists, and checks that `render()` always receives a scene that already holds its answer. No LLM or diffusion model is involved in images or answers.

Exact pixel boxes are taken from the renderer itself: matplotlib `get_window_extent()` after `canvas.draw()`, `getBoundingClientRect()` on `data-entity-id` spans in Chromium, and `textbbox()` / tracked rectangles in Pillow.

## 3. Task families and variation strategy
| Domain | Renderer | Easy | Medium | Hard |
|---|---|---|---|---|
| Charts | matplotlib | single-series bar: extremum / read value | grouped bars (2–3 series): difference / sum | 3–4 series with negatives + rotated ticks + dense rotated labels, or dual-axis line chart (read the *right* axis) |
| Documents | Playwright/Chromium HTML | 3–4 line invoice: total = subtotal + tax, read qty | 5–8 lines: combined line totals / qty | 10–14 lines, 9–12 px fonts, merged headers, watermark, category sums |
| Spatial | Pillow | count blue crates | count crates left of a forklift | partial occlusion by pallets with navy distractors, BFS path reachability, chirality (rotated vs mirrored pentomino) |

Variation axes per family: entity count, density, font size, distractor similarity, occlusion %, axis configuration, currency, category set and question template. All draw from a seeded `numpy.random.default_rng`; task seeds come from `sha256(master_seed, domain, difficulty, index)`.

**Counterfactual twins (20%)** change exactly one parameter so the answer flips while the style stays the same: promote a bar (beats the old maximum by ≥12% of the axis range), change one value by 15–25% of the range, change one invoice quantity, recolour one crate, move the forklift, toggle one shelf cell (path scenes are only kept if a one-cell flip exists), or swap two candidate shapes. The mutation is recorded on twin B and shown in the inspector. **Counterfactual consistency** = share of pairs answered correctly on both A and B; "flip failures" = right on A, wrong on B (the model answered from a prior, not the image).

**Unanswerable slice (10%)**: the evidence is genuinely absent, not just un-asked: a chart category is missing from an otherwise continuous sequence, an invoice PO number is covered by a hatched `[REDACTED]` box, or part of the warehouse floor is redacted with blue crates placed under it and never drawn. `test_gen03` checks the rendered boxes to confirm the evidence is absent.

## 4. The 3-layer audit gate
| Layer | Check | Threshold | Why |
|---|---|---|---|
| L1 geometry | text boxes inside the canvas with margin; pairwise label overlap | ≥4 px; IoU = 0 | overlapping or clipped labels make the answer unreadable |
| L2 readability | glyph height after downscaling to 768 px max edge; WCAG contrast measured on rendered pixels (background = ring median, foreground = most distant pixel) | ≥7 px; ≥3.0:1 | models see a downscaled image, so legibility is judged at that resolution |
| L3 visibility | every ground-truth target loses at most 35% of its area to opaque objects stacked above it (z-order mask) | ≥65% visible | partial occlusion is a fair difficulty knob; disappearance is not |

All three layers always run so the evidence is complete; `failed_layer` (first failing layer) drives the funnel. Rejected candidates are kept (`rejected/*.png`, `rejected.jsonl`) with the violating boxes, and the generator retries with `seed + 7919·attempt` (max 5). Some hard-mode knobs (9 px invoice fonts, faint footers, dense rotated chart labels, pallets covering up to ~42% of a crate) deliberately produce rejections, so the gate's evidence comes from real renders and not from staged failures. Shipped benchmark dataset (seed 2026, n 10): 112 candidates → 108 accepted, 4 rejected (L1 1 × LABEL_OVERLAP, L2 1 × TEXT_TOO_SMALL, L3 2 × TARGET_OCCLUDED).

**Human validation**: a seeded 30-task blind queue (audit metadata hidden) produces a human-verified precision figure and an exportable certificate. The repository ships with no human verdicts, because none have been collected yet; a reviewer adds them in the UI and the certificate reports the resulting precision.

## 5. Grading (deterministic, no LLM judge)
Answers are taken from `<answer>…</answer>`, with fallback to "Final answer:" lines or a short bare reply. Only a truly unextractable reply is a FORMAT_ERROR. Then, by type:
- **numeric**: first number after stripping currency and thousands separators. Relative tolerance 1% for measured values; exact match for counts (`4.5 ≠ 4`).
- **choice**: normalised match; a free-text answer passes only if it mentions exactly one option and that option is correct.
- **boolean**: yes/no canonicalisation. **exact_string**: normalised equality.
- **abstention**: phrasings such as "cannot be determined" or "not enough information" normalise to `UNANSWERABLE`. Abstaining on an answerable task counts as wrong, and answering an unanswerable task is a HALLUCINATION.

## 6. 2-stage perception-vs-reasoning probe
Every task stores `perception_values` (what must be read from the image) and a `reasoning_prompt` (the same problem given those true values in text). When the end-to-end answer is wrong:
- Stage 1 (with image) asks only for the raw evidence as JSON. It is graded per field: numbers within 1%, lists as sets, strings normalised.
- Stage 2 (text only, no image) gives the true evidence and asks for the answer.

| S1 | S2 | Category |
|---|---|---|
| fail | pass | PERCEPTION_ERROR |
| pass | fail | REASONING_ERROR |
| fail | fail | COMPOUND_ERROR |
| pass | pass | REASONING_ERROR (parts correct, composition failed) |
| unparseable main answer | – | FORMAT_ERROR |
| unanswerable task answered | – | HALLUCINATION |

The probe prompts are cached like every other call, so diagnostics cost at most two extra calls per failed task, once.

## 7. Model choices and cost
Everything runs at ₹0. Rendering and auditing run locally on the CPU (generating 100+ tasks in under 45 s is tested). Every model score comes from a real API call, and five providers are supported:

- **Google AI Studio (Gemini REST)**: `gemini-3.5-flash-lite` and `gemini-3.1-flash-lite` by default (`GEMINI_MODELS`). The 2.5 models are closed to new API users (HTTP 404 since late 2026). 3.5 Flash-Lite answered a chart probe in about 3 s; 3.5 Flash was overloaded (503) on 2026-12-02. 2.5 models, if configured, get `thinkingBudget=0` (Flash) or 128.
- **OpenRouter**: at startup the app queries `/api/v1/models` and keeps the models that take image input, produce text, and cost zero (`:free`). `OPENROUTER_MODELS` pins extra models. The shipped benchmark uses NVIDIA `nemotron-3.5-super-vl:free` (a large vision model) and `nemotron-3-nano-omni-30b-a3b-reasoning:free` (a small reasoning model), because they were the discovered free vision models that answered reliably on 2026-12-02 (the Gemma 4 free endpoints returned upstream 429s). They are joined by `gemini-3.5-flash-lite` and `groq:qwen/qwen3.8-27b`, giving four model families from four providers.
- **NVIDIA API catalog** (`NVIDIA_API_KEY`, `nvidia:<model>`): serves the same two Nemotron vision models as OpenRouter's `:free` endpoints. It is used both as a provider and as their **same-model fallback** (below).
- **Groq** (`GROQ_API_KEY`, `groq:<model>`): `qwen/qwen3.8-27b` reads images and answers in under a second. Groq sits behind Cloudflare, which rejects urllib's default User-Agent (HTTP 403 / error 1010), so every request sends `User-Agent: VisProbe/1.0`.
- **Custom OpenAI-compatible endpoint** (`CUSTOM_VLM_BASE_URL`, `CUSTOM_VLM_API_KEY`, `CUSTOM_VLM_MODELS`) for vLLM, Ollama, LM Studio or a paid gateway.

The client is stdlib-only (`urllib`):
- **Cache**: responses are stored in SQLite (`vlm_cache`) under `sha256(image_sha256 | sha256(prompt) | model_id)`, so a repeated call costs zero API calls.
- **Pacing**: 1.5 s between calls per provider; timeout 60 s.
- **Retries**: HTTP 429/500/502/503/504 back off 1/2/4 s and honour `Retry-After`. After that a `TransientError` makes the runner skip the task; the run ends `incomplete`, and Resume retries the skipped tasks.
- **Daily quota**: a 402, or a 429 whose message names a daily limit, raises `QuotaExhausted`. The run stops as `paused_quota` with the provider message and reset time.
- **Same-model fallback** (`VLM_FALLBACKS`, on by default for the two Nemotron models): a `QuotaExhausted`, or a `TransientError` after all retries, on the primary provider sends the call to a provider serving the same weights. The exhausted provider is skipped for `VLM_QUOTA_COOLDOWN_S` (1 h). The answer's stored JSON gets `x_visprobe_route` {requested, served_by, provider, why}, and `results.md` counts answers per provider. Falling back to a *different* model is not offered, because a run's accuracy would then mix two models. One caveat remains: two hosts of the same weights can differ in quantisation or serving defaults, which is why every route is recorded. If the fallback is also exhausted, the run pauses as `paused_quota` as before.
- **Blocked or empty responses**: safety blocks, `content_filter` and empty content are graded FORMAT_ERROR with `blocked_reason` kept.
- **Token-budget retry**: an empty reply cut off by the output budget (`finish_reason=length`, Gemini `MAX_TOKENS`) is retried once with `VLM_MAX_TOKENS_RETRY` (8192). If it is still empty, the reason is marked `retried with max_tokens=8192` and stays a FORMAT_ERROR. Resume re-evaluates results that were truncated before the retry existed, but never in replay mode.
- **Raw responses**: the full provider JSON is stored per result.
- **Replay mode**: `VLM_MODE=replay` serves only from the cache and refuses network calls.
- **Resume**: evaluation is resumable at task granularity. Finished results are never re-requested, and a server restart turns running jobs into `paused`.

**Benchmark provenance.** `scripts/run_benchmark.py` generates the seed-2026 / n-10 dataset and evaluates the chosen models with diagnostics on. It orders tasks by `sha256(uid)` (a fixed domain-mixed order), with counterfactual twins sharing their pair's key so A and B are evaluated back to back. It alternates models in chunks of 10, so a quota stop still leaves every model on the same tasks and every prefix contains whole pairs. A resumed run first finishes pairs that already have one twin done. It writes `artifacts/benchmark/visprobe_benchmark.db` and `results.md`. The app imports that DB on first start, only when no app DB exists yet.

**Tests.** 80 offline tests run the real client, parsers, retry and quota handling, cache, runner, resume and exports against a local `http.server` stub (`tests/stub_api.py`) that speaks the Gemini and OpenAI wire formats. 12 `@pytest.mark.live` tests call the real providers (Gemini, OpenRouter, NVIDIA, Groq), with the fallback switched off so each test measures its own provider. They skip when the key is absent, or when the provider reports its daily quota exhausted (the reason is shown), and fail on any other error. The stub exists only under `tests/`, and the application has no code path to it.

## 8. Determinism and reproducibility
Everything VisProbe controls is a pure function of the CLI seed (`--seed`, 2026 for the shipped benchmark). Model answers are the only non-deterministic input, and they are recorded once and then replayed.

| Seeded / deterministic | How |
|---|---|
| Scene data | `numpy.random.default_rng(task_seed)`, with `task_seed = sha256(master_seed, domain, difficulty, index)` |
| Ground truth | computed by `build_scene` from the scene data before any renderer runs (§2) |
| PNG bytes | fixed canvas sizes and DPI, DejaVu fonts loaded from matplotlib's bundled files (no system or web fonts), Chromium with `--font-render-hinting=none`, no PNG timestamps. Every image's SHA-256 is in `manifest.json`. Byte-identical on the same OS and toolchain (see the pins below) |
| Counterfactual twins and unanswerable tasks | chosen by position in the generation plan (`plan()` in `engine/factory.py`); twin B uses `sha256(..., "cf")` |
| Audit gate | pure geometry and pixel checks on the rendered PNG; retries use `seed + 7919·attempt` |
| Task order | `sha256(task uid)`, counterfactual twins back to back (`runner.order_key`) |
| Human validation queue | `random.Random(7).sample(...)` over the accepted tasks sorted by id: the same 30 tasks every time |

`tests/test_determinism.py` checks this: identical seeds give identical questions, answers, scene graphs and image hashes; different seeds diverge; ground truth exists with every renderer disabled; and a full factory run twice gives the same accepted and rejected tasks, twins, unanswerable picks, audit decisions and `manifest.json` hashes. The task-order key and the human queue are tested too.

**Non-deterministic parts and how they are pinned down**
- **Raw responses.** Every provider reply is stored as returned (`eval_results.raw_api_json`, plus `x_visprobe_route` when a fallback served it). All metrics are recomputed from these rows.
- **Cache.** Responses are keyed by `sha256(image_sha256 | sha256(prompt) | model_id)`. Running the same model on the same dataset again makes zero API calls.
- **Replay.** `VLM_MODE=replay` serves only from the cache and raises instead of touching the network. The shipped `visprobe_benchmark.db` holds 392 cached responses (367 results plus diagnostic probes). Re-running `gemini-3.5-flash-lite` and `nemotron-3.5-super-vl` in replay mode with every API key unset gave 108/108 tasks and metrics identical to the shipped runs (overall, per domain and difficulty, failure breakdown, counterfactual pairs, stage-1/stage-2).
- **Toolchain pins.** The Docker image pins the base image by digest (`python:3.12.16-slim@sha256:…`) and every Python package to an exact version (`requirements.txt`). The rendering stack is pinned to the versions that rendered the shipped dataset: matplotlib 3.10.8, Pillow 12.3.0, numpy 2.4.6 and Playwright 1.60.0 (Chromium build 1223). Inside the image, regenerating a dataset is byte-identical (`test_det04` runs in Docker).
- **Shipped dataset vs Docker.** `benchmark_s2026_n10` was rendered on the Windows host that ran the benchmark, and it regenerates there byte for byte. Regenerated in Docker (Linux), it has the same 108 task ids, scene graphs, ground truth and audit decisions. The 36 chart images are pixel-identical but their PNG bytes differ, because Linux and Windows wheels ship different zlib builds. The 36 spatial and 36 document images differ by anti-aliasing, because Pillow's bundled FreeType and Chromium rasterise text differently per OS. Replay is unaffected, since cache keys use the `image_sha256` stored with each task. For byte-identical PNGs in Docker *and* matching shipped hashes, the dataset would have to be regenerated in Docker and the benchmark re-run on those images.

**Databases.** There are two SQLite files, with the same schema:
- `artifacts/benchmark/visprobe_benchmark.db` is the **benchmark DB**: the frozen, shipped result of `scripts/run_benchmark.py` (dataset, tasks, runs, raw responses, cache). It is the starter database, and nothing in the app writes to it.
- `data/visprobe.db` (`VISPROBE_DB`; `/app/data/visprobe.db` on the Docker volume) is the **app DB**. On first start, when it does not exist yet, it is created as a copy of the benchmark DB (`VISPROBE_BENCHMARK_DB` overrides the source path). After that, new datasets, runs and human verdicts go only to the app DB. `docker compose down -v` deletes it, and the next start copies the benchmark DB again.

**Zero-cost setup.** Every model in the benchmark runs on a free tier with no billing attached: Gemini AI Studio (`gemini-3.5-flash-lite`), OpenRouter `:free` models, the NVIDIA API catalog, and Groq. Free tiers have daily quotas. Pacing, retries, the same-model fallback and `paused_quota` + Resume (§7) let a benchmark complete over one or more days without paid calls, and replay mode re-presents the results with no key at all.

## 9. Engineering decisions and deviations from the original spec
- **sqlite3 (stdlib)** instead of SQLAlchemy/SQLModel: the same schema with fewer dependencies. WAL and `busy_timeout=5000` are set on every connection, and each connection is short-lived so the background workers never lock UI reads.
- **Framework-agnostic handlers**: routes are plain functions registered in `backend/routers`, so they are unit-tested without a web server. `main.py` mounts them on FastAPI, or on bare Starlette if FastAPI is absent.
- **Frontend**: React + TypeScript bundled with **esbuild**, with dependency-free SVG charts and a small CSS design-token file instead of Recharts, Tailwind and Vite. This keeps the Docker build small and deterministic and was fully built and browser-tested offline. Colours, layout and screens follow DESIGN.md.
- **HALLUCINATION** was added as a sixth category, because abstention failures are neither perception nor reasoning errors. FORMAT_ERROR is used in place of the PRD's INSTRUCTION_FORMAT_ERROR, matching the DB schema and tests.
- The UI is served by the API container (one service on :8000); the static bundle needs no separate web server.

## 10. Limitations
- **Qwen 3.8 27B is partial (43/108, `paused_quota`).** Groq's free tier allows 200,000 tokens/day for this model, and as a reasoning model it uses about 4,900 tokens per task with diagnostics on. Its numbers cover 43 tasks of the shared task order (n is small, so ±10 points is plausible). `python scripts/run_benchmark.py` resumes it once the rolling 24 h window frees tokens. The other three models are complete (108/108).
- **Same weights, two hosts.** 74 of Super-VL's and 79 of Nano-Omni's 108 answers came from NVIDIA's API after OpenRouter's 50-requests/day free quota ran out. The weights are the same, but quantisation or serving defaults can differ between hosts, so every answer records which endpoint served it (`x_visprobe_route`, the "Served by" table in `results.md`).
- **Reasoning models can run out of output budget.** 7 Nano-Omni and 3 Super-VL answers on hard spatial tasks are empty even after the 8192-token retry (`finish_reason=length`). They are graded FORMAT_ERROR, which is the honest outcome under a fixed budget, but they say nothing about whether the model would eventually have reached the right answer. Long reasoning calls also need `VLM_TIMEOUT_S` above the 60 s default; the benchmark used 240 s.
- **Redactions are graded strictly.** A model that answers `[REDACTED]` for a hidden PO number is counted as HALLUCINATION, because the question has no answer and the expected reply is an abstention. That is deliberate, but it is stricter than a human reader would be.
- Free-tier model lists, names and limits change. Discovery picks up new `:free` vision models, but some of them (Gemma 4 on 2026-12-02) can be rate-limited upstream regardless of the user's quota. Such calls are retried, then recorded per task as errors, and the run ends `incomplete` and resumable.
- PNG hashes are byte-identical only on the same OS and toolchain. The shipped dataset was rendered on Windows, so a Docker regeneration differs in PNG bytes (and, for spatial and document images, in anti-aliased pixels), while task ids, scene graphs, ground truth and audit decisions match (§8).
- L2 contrast is measured per text box with a ring-median background. Text over a gradient could be mis-estimated; the generators avoid gradients under text.
- The integration-failure case (S1 pass, S2 pass, end-to-end wrong) is folded into REASONING_ERROR. A finer taxonomy is future work.
