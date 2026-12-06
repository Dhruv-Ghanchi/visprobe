from __future__ import annotations
import csv, datetime as dt, io, json
from collections import Counter
from .. import config
from ..database import q, q1
from ..runner import create_run, submit
from ..vlm_client import KEY_ENV, any_provider_configured, check_provider, discover_openrouter_models, model_catalog, providers

ACTIVE = ("queued", "running")
from . import FileResult, HTTPError, image_url, route


def _ts(s):
    try:
        return dt.datetime.fromisoformat(s)
    except (TypeError, ValueError):
        return None


def _run(r):
    r = dict(r)
    r["summary"] = json.loads(r.pop("summary_metrics_json") or "null")
    r["errors"] = json.loads(r.pop("errors_json", None) or "[]")
    r["eta_s"] = None
    started, upd = _ts(r.get("started_at")), _ts(r.get("updated_at"))
    session_done = (r.get("n_done") or 0) - (r.get("session_start_done") or 0)
    if r["status"] in ACTIVE and started and upd and session_done > 0:   # ETA from this session's measured throughput
        per_task = (upd - started).total_seconds() / session_done
        r["eta_s"] = round(per_task * max(0, (r.get("n_total") or 0) - (r.get("n_done") or 0)))
    return r


@route("GET", "/api/health")
def health():
    prov = providers()
    return dict(status="ok", vlm_mode=config.VLM_MODE, any_provider=any_provider_configured(),
                providers={k: v["configured"] for k, v in prov.items()},
                gemini_key=prov["gemini"]["configured"], openrouter_key=prov["openrouter"]["configured"])


@route("GET", "/api/providers")
def list_providers():
    return dict(vlm_mode=config.VLM_MODE, any_provider=any_provider_configured(), providers=providers())


@route("GET", "/api/providers/test")
def test_provider_connection(provider: str = None, model: str = None):
    """One tiny, uncached, real API call (optionally to a specific model)."""
    if provider not in KEY_ENV:
        raise HTTPError(400, "provider must be one of " + ", ".join(KEY_ENV))
    return check_provider(provider, model or None)


@route("GET", "/api/models")
def list_models(refresh: bool = False):
    if refresh and config.OPENROUTER_DISCOVERY:
        discover_openrouter_models()
    return model_catalog()


@route("POST", "/api/evaluations")
def create_eval(body: dict):
    ds, model = body.get("dataset_id"), body.get("model")
    if not q1("SELECT id FROM datasets WHERE id=? AND status='completed'", (ds,)):
        raise HTTPError(400, "dataset not found or not finished generating")
    m = next((m for m in model_catalog() if m["id"] == model), None)
    if not m:
        raise HTTPError(400, f"unknown model {model}")
    if not m["available"] and config.VLM_MODE != "replay":
        need = KEY_ENV[m["provider"]]
        raise HTTPError(400, f"{model} needs {need} in .env (then restart the server)")
    limit = body.get("limit")
    try:
        limit = int(limit) if limit not in (None, "", 0, "0") else None
    except (TypeError, ValueError):
        raise HTTPError(400, "limit must be an integer")
    rid = create_run(ds, model, bool(body.get("enable_diagnostics", True)), limit=limit)
    submit(rid)
    return get_eval(rid)


@route("POST", "/api/evaluations/{run_id}/resume")
def resume_eval(run_id: str):
    """Continue a paused / quota-paused / incomplete run from its next unfinished task (finished tasks are kept,
    re-tried tasks hit the response cache for any call that already succeeded)."""
    r = get_eval(run_id)
    if r["status"] in ACTIVE:
        raise HTTPError(409, "run is already running")
    if r["status"] == "completed":
        raise HTTPError(409, "run is already complete")
    submit(run_id)
    return get_eval(run_id)


@route("GET", "/api/evaluations")
def list_evals(dataset_id: str = None):
    if dataset_id:
        return [_run(r) for r in q("SELECT * FROM eval_runs WHERE dataset_id=? ORDER BY created_at DESC", (dataset_id,))]
    return [_run(r) for r in q("SELECT * FROM eval_runs ORDER BY created_at DESC")]


@route("GET", "/api/evaluations/{run_id}")
def get_eval(run_id: str):
    r = q1("SELECT * FROM eval_runs WHERE id=?", (run_id,))
    if not r:
        raise HTTPError(404, "run not found")
    return _run(r)


def _results(run_id):
    return q("""SELECT r.*, t.task_id AS short_id, t.domain, t.difficulty, t.task_type, t.is_unanswerable, t.counterfactual_pair_id,
                t.counterfactual_role, t.dataset_id, t.image_path FROM eval_results r JOIN tasks t ON t.id=r.task_id WHERE r.run_id=? ORDER BY t.task_id""", (run_id,))


@route("GET", "/api/evaluations/{run_id}/export")
def export_eval(run_id: str, fmt: str = "json"):
    run, rows = get_eval(run_id), _results(run_id)
    if fmt == "csv":
        buf = io.StringIO()
        cols = ["short_id", "domain", "difficulty", "task_type", "is_unanswerable", "counterfactual_pair_id", "parsed_answer", "is_correct",
                "failure_category", "blocked_reason", "stage1_correct", "stage2_correct", "latency_ms", "tokens_used", "cached",
                "raw_response"]
        w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
        w.writeheader(); w.writerows(rows)
        return FileResult(buf.getvalue().encode(), "text/csv", f"{run_id}_{run['model_name'].replace('/', '_')}.csv")
    return FileResult(json.dumps(dict(run=run, results=rows), indent=2).encode(), "application/json", f"{run_id}.json")


def _latest_runs(dataset_id):
    """Latest run per model that has stored results (completed, or partial: paused / quota-paused / incomplete)."""
    seen, out = set(), []
    for r in list_evals(dataset_id):
        s = r["summary"]
        if r["model_name"] in seen or not s or not s.get("n_tasks") or r["status"] in ACTIVE + ("failed",):
            continue
        seen.add(r["model_name"]); out.append(r)
    return out


@route("GET", "/api/overview")
def overview(dataset_id: str = None):
    if not dataset_id:
        r = q1("""SELECT d.id FROM datasets d JOIN eval_runs e ON e.dataset_id=d.id JOIN eval_results x ON x.run_id=e.id
                  GROUP BY d.id ORDER BY MAX(e.created_at) DESC LIMIT 1""") or q1("SELECT id FROM datasets WHERE status='completed' ORDER BY created_at DESC LIMIT 1")
        if not r:
            return dict(dataset=None, runs=[], kpis={})
        dataset_id = r["id"]
    from .datasets import get_dataset
    ds = get_dataset(dataset_id)
    runs = sorted(_latest_runs(dataset_id), key=lambda r: -((r["summary"] or {}).get("overall_acc") or 0))
    acc, rej = ds["total_accepted"] or 0, ds["total_rejected"] or 0
    kpis = dict(audit_pass_rate=round(100 * acc / (acc + rej), 1) if acc + rej else None, accepted=acc, rejected=rej)
    if runs:
        top = runs[0]["summary"]
        kpis.update(top_model=runs[0]["model_name"], top_acc=top["overall_acc"], top_n=top["n_tasks"], top_coverage=top.get("coverage"), top_easy=top["by_difficulty"]["easy"],
                    top_hard=top["by_difficulty"]["hard"], top_cf=top["counterfactual_pair_acc"])
        fails = Counter()
        for r in runs:
            fails.update(r["summary"]["failure_breakdown"])
        tot = sum(fails.values()) or 1
        kpis["failure_split"] = {k: round(100 * v / tot, 1) for k, v in fails.most_common()}
    return dict(dataset=ds, runs=runs, kpis=kpis)


@route("GET", "/api/inspector")
def inspector(dataset_id: str, run_id: str = None, domain: str = None, difficulty: str = None, outcome: str = "all", category: str = None):
    tasks = q("SELECT * FROM tasks WHERE dataset_id=? AND audit_passed=1 ORDER BY task_id", (dataset_id,))
    res = {r["task_id"]: r for r in q("SELECT * FROM eval_results WHERE run_id=?", (run_id,))} if run_id else {}
    pair_ok = {}
    for t in tasks:
        r = res.get(t["id"])
        if t["counterfactual_pair_id"] and r:
            pair_ok.setdefault(t["counterfactual_pair_id"], {})[t["counterfactual_role"]] = r["is_correct"]
    out = []
    for t in tasks:
        r = res.get(t["id"])
        if domain and t["domain"] != domain or difficulty and t["difficulty"] != difficulty:
            continue
        flip = bool(t["counterfactual_pair_id"] and pair_ok.get(t["counterfactual_pair_id"], {}).get("A") == 1
                    and pair_ok.get(t["counterfactual_pair_id"], {}).get("B") == 0)
        if outcome == "failed" and not (r and not r["is_correct"]): continue
        if outcome == "cf_flips" and not flip: continue
        if outcome == "counterfactual" and not t["counterfactual_pair_id"]: continue
        if outcome == "unanswerable" and not t["is_unanswerable"]: continue
        if category and not (r and r["failure_category"] == category): continue
        out.append(dict(id=t["id"], task_id=t["task_id"], domain=t["domain"], difficulty=t["difficulty"], task_type=t["task_type"],
                        image_url=image_url(t["dataset_id"], t["image_path"]), is_counterfactual=bool(t["is_counterfactual"]),
                        is_unanswerable=bool(t["is_unanswerable"]), cf_flip=flip,
                        is_correct=None if not r else bool(r["is_correct"]), failure_category=r["failure_category"] if r else None))
    return out
