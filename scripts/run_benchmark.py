"""Reproduce the shipped real-model benchmark: artifacts/benchmark/visprobe_benchmark.db (+ results.md).

    python scripts/run_benchmark.py                 # create or resume
    python scripts/run_benchmark.py --fresh         # start again from a clean DB (deletes the benchmark DB + dataset)
    python scripts/run_benchmark.py --models nvidia/nemotron-3.5-super-vl:free,gemini-3.5-flash-lite

Every number comes from a real API response stored in the DB (eval_results.raw_api_json). Free tiers have small daily
quotas (OpenRouter free keys: ~50 requests/day). With NVIDIA_API_KEY set, the Nemotron runs continue on NVIDIA's API
(same weights, recorded as x_visprobe_route); without a fallback a run that hits the quota is left 'paused_quota' and
this script resumes it the next day. Models are evaluated in alternating chunks over the same fixed, domain-mixed task
order, so even a partial benchmark compares all models on exactly the same tasks.
"""
from __future__ import annotations
import argparse, datetime as dt, json, os, shutil, sqlite3, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
BENCH_DIR = ROOT / "artifacts" / "benchmark"
BENCH_DB = BENCH_DIR / "visprobe_benchmark.db"
DEFAULT_MODELS = ("nvidia/nemotron-3.5-super-vl:free,nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free,"
                  "gemini-3.5-flash-lite,groq:qwen/qwen3.8-27b")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--n", type=int, default=10, help="samples per (domain, difficulty)")
    ap.add_argument("--models", default=DEFAULT_MODELS, help="comma separated model ids")
    ap.add_argument("--chunk", type=int, default=10, help="tasks per model before switching to the next model")
    ap.add_argument("--no-diagnostics", action="store_true", help="skip the 2-stage perception/reasoning probe")
    ap.add_argument("--fresh", action="store_true", help="delete the existing benchmark DB and dataset first")
    a = ap.parse_args()

    # point the backend at the benchmark DB *before* importing it; free tiers allow ~20 req/min -> pace accordingly
    os.environ["VISPROBE_DB"] = str(BENCH_DB)
    os.environ.setdefault("VLM_PACING_S", "3.2")
    os.environ.setdefault("OPENROUTER_DISCOVERY", "0")
    ds_id = f"benchmark_s{a.seed}_n{a.n}"
    BENCH_DIR.mkdir(parents=True, exist_ok=True)
    if a.fresh:
        for p in (BENCH_DB, Path(str(BENCH_DB) + "-wal"), Path(str(BENCH_DB) + "-shm")):
            p.unlink(missing_ok=True)

    from backend import config
    from backend.database import ex, init_db, now, q, q1
    from backend.routers.datasets import _generate_job
    from backend.runner import compute_metrics, create_run, execute_run
    from backend.vlm_client import model_catalog

    if a.fresh:
        shutil.rmtree(config.DATASETS_DIR / ds_id, ignore_errors=True)
    init_db()

    if not q1("SELECT id FROM datasets WHERE id=? AND status='completed'", (ds_id,)):
        print(f"generating dataset {ds_id} (seed={a.seed}, n={a.n}) ...", flush=True)
        ex("DELETE FROM tasks WHERE dataset_id=?", (ds_id,)); ex("DELETE FROM datasets WHERE id=?", (ds_id,))
        cfg = dict(seed=a.seed, n_per=a.n, include_cf=True, include_unans=True)
        ex("INSERT INTO datasets (id,name,seed,config_json,total_requested,status,progress_pct,created_at) VALUES (?,?,?,?,?,?,?,?)",
           (ds_id, f"VisProbe benchmark (seed {a.seed})", a.seed, json.dumps(cfg), a.n * 9, "running", 0, now()))
        _generate_job(ds_id, cfg)
    ds = q1("SELECT * FROM datasets WHERE id=?", (ds_id,))
    if ds["status"] != "completed":
        sys.exit(f"dataset generation failed: {ds['error']}")
    print(f"dataset {ds_id}: {ds['total_accepted']} accepted / {ds['total_rejected']} rejected tasks", flush=True)

    models = [m.strip() for m in a.models.split(",") if m.strip()]
    catalog = {m["id"]: m for m in model_catalog()}
    runs = {}
    for m in models:
        if m in catalog and not catalog[m]["available"]:
            sys.exit(f"{m}: provider key missing - add it to .env")
        r = q1("SELECT id FROM eval_runs WHERE dataset_id=? AND model_name=? ORDER BY created_at LIMIT 1", (ds_id, m))
        runs[m] = r["id"] if r else create_run(ds_id, m, enable_diagnostics=not a.no_diagnostics)

    active = [m for m in models if q1("SELECT status FROM eval_runs WHERE id=?", (runs[m],))["status"] not in ("completed", "paused_quota")]
    # a quota-paused run from an earlier day gets another chance today
    active += [m for m in models if m not in active and q1("SELECT status FROM eval_runs WHERE id=?", (runs[m],))["status"] == "paused_quota"]
    while active:
        for m in list(active):
            rid = runs[m]
            before = q1("SELECT n_done FROM eval_runs WHERE id=?", (rid,))["n_done"] or 0
            execute_run(rid, max_new=a.chunk)
            r = q1("SELECT * FROM eval_runs WHERE id=?", (rid,))
            print(f"  {m}: {r['status']:<12} {r['n_done']}/{r['n_total']} done, {r['n_errors']} errors this pass"
                  + (f"  ({r['error']})" if r["error"] else ""), flush=True)
            if r["status"] in ("completed", "paused_quota", "failed") or (r["n_done"] or 0) == before:
                active.remove(m)   # finished, out of quota, or no progress this pass (stop instead of hammering the API)

    # make the DB a single self-contained file for shipping
    with sqlite3.connect(BENCH_DB) as c:
        c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        c.execute("PRAGMA journal_mode=DELETE")
    c = sqlite3.connect(BENCH_DB); c.execute("VACUUM"); c.close()

    rows = []
    for m in models:
        r = q1("SELECT * FROM eval_runs WHERE id=?", (runs[m],))
        rows.append((m, r, compute_metrics(runs[m])))
    write_results(ds, rows, a)
    print(f"\nwrote {BENCH_DB.relative_to(ROOT)} and {(BENCH_DIR / 'results.md').relative_to(ROOT)}")


def _f(v):
    return "-" if v is None else f"{v:.1f}"


def write_results(ds, rows, a):
    from backend.database import q1
    first = q1("SELECT MIN(created_at) a FROM eval_runs WHERE dataset_id=?", (ds["id"],))["a"]
    last = q1("SELECT MAX(finished_at) b FROM eval_runs WHERE dataset_id=?", (ds["id"],))["b"]
    lines = [
        "# VisProbe benchmark - real model results", "",
        f"* Dataset: `{ds['id']}` - `python -m engine.factory --seed {a.seed} --n {a.n}` -> "
        f"{ds['total_accepted']} audited tasks ({ds['total_rejected']} rejected by the auditor)",
        f"* Evaluated: {first[:10] if first else '-'} .. {last[:10] if last else '-'} (UTC), temperature 0, "
        f"2-stage diagnostics {'off' if a.no_diagnostics else 'on'}",
        "* Task order: sha256(task uid), counterfactual twins back to back (A then B) - a fixed, domain-mixed order shared by every model",
        "* Every number below is computed from stored API responses (`eval_results.raw_api_json`).", "",
        "| Model | Status | Tasks evaluated | Accuracy | Easy | Medium | Hard | Chart | Document | Spatial | Abstention | CF pair acc | Avg latency (ms) | Tokens |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for m, r, s in rows:
        d, b = s["by_difficulty"], s["by_domain"]
        lines.append(f"| `{m}` | {r['status']} | {s['n_tasks']}/{s['n_total']} | {_f(s['overall_acc'])} | {_f(d['easy'])} | {_f(d['medium'])} | "
                     f"{_f(d['hard'])} | {_f(b['chart'])} | {_f(b['document'])} | {_f(b['spatial'])} | {_f(b['unanswerable'])} | "
                     f"{_f(s['counterfactual_pair_acc'])} ({s['counterfactual_pairs']} pairs) | {s['avg_latency_ms'] or '-'} | {s['tokens_used']} |")
    lines += ["", "Accuracies are percentages over the tasks evaluated so far.", "", "## Failure attribution", "",
              "| Model | " + " | ".join(c for c in ("PERCEPTION_ERROR", "REASONING_ERROR", "COMPOUND_ERROR", "HALLUCINATION", "FORMAT_ERROR")) + " | Stage-1 pass | Stage-2 pass |",
              "|---|---|---|---|---|---|---|---|"]
    for m, r, s in rows:
        fb = s["failure_breakdown"]
        lines.append(f"| `{m}` | " + " | ".join(str(fb.get(c, 0)) for c in ("PERCEPTION_ERROR", "REASONING_ERROR", "COMPOUND_ERROR", "HALLUCINATION", "FORMAT_ERROR"))
                     + f" | {_f(s['stage1_pass_rate'])} | {_f(s['stage2_pass_rate'])} |")
    lines += ["", "## Served by", "",
              "Answers per provider. A Nemotron run first asks OpenRouter (`:free`); when that daily quota is used up the same "
              "weights are called on NVIDIA's API (`x_visprobe_route` in the stored JSON names the model and provider that answered).", "",
              "| Model | Answers | Primary provider | Same-model fallback |", "|---|---|---|---|"]
    from backend.database import q
    for m, r, s in rows:
        res = q("SELECT raw_api_json FROM eval_results WHERE run_id=?", (r["id"],))
        fb = {}
        for x in res:
            try:
                route = json.loads(x["raw_api_json"] or "{}").get("x_visprobe_route")
            except ValueError:
                route = None
            if route:
                fb[route["served_by"]] = fb.get(route["served_by"], 0) + 1
        n_fb = sum(fb.values())
        lines.append(f"| `{m}` | {len(res)} | {len(res) - n_fb} | " + (", ".join(f"{v} via `{k}`" for k, v in fb.items()) or "-") + " |")
    (BENCH_DIR / "results.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
