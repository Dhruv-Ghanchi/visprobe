"""Evaluation orchestrator + metrics. Runs in a background worker thread; progress persisted to SQLite.

A run is resumable: results are written per task, and execute_run() only processes tasks that have no result yet.
Tasks are visited in a fixed, domain-mixed order (sha256 of the task uid) so a partially completed run - e.g. one
paused by a daily free-tier quota - is still a fair sample across chart / document / spatial tasks, and two models
evaluated on the same dataset cover the same task prefix.
"""
from __future__ import annotations
import hashlib, json, uuid
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from . import config
from .database import ex, now, q, q1
from .diagnostics import attribute_failure, run_probe
from .grader import extract_answer, grade, normalize
from .vlm_client import CacheMiss, QuotaExhausted, VLMClient, VLMError, is_truncated, provider_of

EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="visprobe-worker")
MAX_ERRORS_KEPT = 50


def build_prompt(spec: dict) -> str:
    p = spec["question"]
    if spec["answer_type"] == "choice" and spec.get("options"):
        p += f"\nChoose one of: {', '.join(spec['options'])}."
    elif spec["answer_type"] == "boolean":
        p += "\nAnswer yes or no."
    elif spec["answer_type"] == "numeric":
        p += "\nAnswer with a single number."
    return p


def image_bytes(spec: dict) -> bytes:
    with open(config.DATASETS_DIR / spec["dataset_id"] / spec["image_path"], "rb") as fh:
        return fh.read()


def order_key(task_uid: str, pair_id: str = None, role: str = None) -> str:
    """sha256 of the task uid; counterfactual twins share the key of their pair (then A before B), so they are always
    evaluated back to back and every evaluated prefix contains complete pairs."""
    if pair_id:
        ds = task_uid.split(":", 1)[0]
        return hashlib.sha256(f"{ds}:pair:{pair_id}".encode()).hexdigest() + (role or "")
    return hashlib.sha256(task_uid.encode()).hexdigest()


def _pair(t: dict):
    s = json.loads(t["spec_json"])
    return s.get("counterfactual_pair_id"), s.get("counterfactual_role")


def run_tasks(run: dict) -> list:
    """The run's task list in evaluation order (respects the optional per-run task limit)."""
    tasks = q("SELECT id, spec_json FROM tasks WHERE dataset_id=? AND audit_passed=1", (run["dataset_id"],))
    tasks.sort(key=lambda t: order_key(t["id"], *_pair(t)))
    return tasks[: run.get("task_limit") or None]


def create_run(dataset_id: str, model: str, enable_diagnostics=True, temperature=0.0, limit: int = None) -> str:
    rid = f"run_{uuid.uuid4().hex[:10]}"
    ex("""INSERT INTO eval_runs (id,dataset_id,model_name,provider,temperature,enable_diagnostics,status,progress_pct,created_at,
          task_limit,n_total,n_done,n_errors,errors_json,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
       (rid, dataset_id, model, provider_of(model), temperature, int(enable_diagnostics), "queued", 0, now(),
        int(limit) if limit else None, 0, 0, 0, "[]", now()))
    n = len(run_tasks(q1("SELECT * FROM eval_runs WHERE id=?", (rid,))))
    ex("UPDATE eval_runs SET n_total=? WHERE id=?", (n, rid))
    return rid


def submit(rid: str, max_new: int = None):
    ex("UPDATE eval_runs SET status='queued', error=NULL, updated_at=? WHERE id=?", (now(), rid))
    return EXECUTOR.submit(execute_run, rid, None, max_new)


def _finish(rid: str, status: str, error: str = None):
    ex("UPDATE eval_runs SET status=?, error=?, current_task=NULL, summary_metrics_json=?, finished_at=?, updated_at=? WHERE id=?",
       (status, error, json.dumps(compute_metrics(rid)), now(), now(), rid))


def _evaluate_task(client, run: dict, t: dict) -> tuple:
    """One task: main call (+ two-stage probe on wrong answers). Returns the eval_results row values."""
    spec = json.loads(t["spec_json"])
    model, diag = run["model_name"], bool(run["enable_diagnostics"])
    img = image_bytes(spec)
    r = client.complete(model, build_prompt(spec), image_bytes=img, image_sha=spec["image_sha256"], kind="main")
    blocked = r.get("blocked")
    ans = None if blocked else extract_answer(r["text"])
    ok = ans is not None and grade(ans, spec)
    cat, probe = "NONE", {}
    if not ok:
        if ans is None:
            cat = "FORMAT_ERROR"          # unparseable, empty, or blocked by the provider's safety filter
        elif spec["is_unanswerable"]:
            cat = "HALLUCINATION"
        elif diag:
            probe = run_probe(client, model, spec, img)
            cat = attribute_failure(True, probe["stage1_correct"], probe["stage2_correct"])
        else:
            cat = "UNDIAGNOSED"
    return (run["id"], t["id"], r["text"], normalize(ans) if ans is not None else None, int(ok), r["latency_ms"], r["tokens"], cat,
            probe.get("stage1_response"), None if not probe else int(probe["stage1_correct"]),
            probe.get("stage2_response"), None if not probe else int(probe["stage2_correct"]), int(r["cached"]),
            r.get("api_json"), blocked or None)


def execute_run(rid: str, client: VLMClient = None, max_new: int = None):
    """Evaluate every task of the run that has no result yet. max_new: stop (status 'paused') after that many new results."""
    client = client or VLMClient()
    run = q1("SELECT * FROM eval_runs WHERE id=?", (rid,))
    tasks = run_tasks(run)
    if client.mode != "replay":   # answers cut off by the old token budget get one more try with VLM_MAX_TOKENS_RETRY
        for r in q("SELECT id, blocked_reason FROM eval_results WHERE run_id=?", (rid,)):
            if is_truncated(r["blocked_reason"]):
                ex("DELETE FROM eval_results WHERE id=?", (r["id"],))
    done = {r["task_id"] for r in q("SELECT task_id FROM eval_results WHERE run_id=?", (rid,))}
    pairs = {}
    for t in tasks:
        pid = _pair(t)[0]
        if pid:
            pairs.setdefault(pid, []).append(t["id"])
    # first complete the pairs whose other twin is already evaluated (runs started before pair ordering existed)
    half_done = lambda t: any(o in done for o in pairs.get(_pair(t)[0], []) if o != t["id"])
    pending = sorted((t for t in tasks if t["id"] not in done), key=lambda t: 0 if half_done(t) else 1)
    n_total, n_done, errors = len(tasks), len(done), []
    ex("""UPDATE eval_runs SET status='running', error=NULL, n_total=?, n_done=?, n_errors=0, errors_json='[]', started_at=?,
          session_start_done=?, progress_pct=?, updated_at=? WHERE id=?""",
       (n_total, n_done, now(), n_done, round(100 * n_done / n_total, 1) if n_total else 100, now(), rid))
    new = 0
    try:
        for t in pending:
            if max_new is not None and new >= max_new:
                _finish(rid, "paused", f"paused after {new} tasks this session - press Resume to continue")
                return
            ex("UPDATE eval_runs SET current_task=?, updated_at=? WHERE id=?", (t["id"].split(":", 1)[-1], now(), rid))
            try:
                row = _evaluate_task(client, run, t)
            except QuotaExhausted as e:
                _finish(rid, "paused_quota", f"provider quota exhausted: {e}"[:500])
                return
            except (VLMError, CacheMiss, OSError) as e:   # transient after retries, bad request, replay miss, missing image
                errors.append(dict(task=t["id"].split(":", 1)[-1], error=f"{type(e).__name__}: {e}"[:300], at=now()))
                ex("UPDATE eval_runs SET n_errors=?, errors_json=?, updated_at=? WHERE id=?",
                   (len(errors), json.dumps(errors[-MAX_ERRORS_KEPT:]), now(), rid))
                continue
            ex("""INSERT INTO eval_results (run_id,task_id,raw_response,parsed_answer,is_correct,latency_ms,tokens_used,failure_category,
                  stage1_perception_response,stage1_correct,stage2_reasoning_response,stage2_correct,cached,raw_api_json,blocked_reason)
                  VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", row)
            new += 1
            n_done += 1
            ex("UPDATE eval_runs SET n_done=?, progress_pct=?, updated_at=? WHERE id=?",
               (n_done, round(100 * n_done / n_total, 1), now(), rid))
        if n_done >= n_total:
            _finish(rid, "completed")
        else:
            _finish(rid, "incomplete", f"{n_total - n_done} task(s) failed with API errors - press Resume to retry them")
    except Exception as e:  # never leave a run stuck in 'running'
        _finish(rid, "failed", f"{type(e).__name__}: {e}"[:500])
        raise


def _pct(a, b):
    return round(100.0 * a / b, 1) if b else None


def compute_metrics(rid: str) -> dict:
    rows = q("""SELECT r.*, t.domain, t.difficulty, t.is_unanswerable, t.counterfactual_pair_id, t.counterfactual_role
                FROM eval_results r JOIN tasks t ON t.id=r.task_id WHERE r.run_id=?""", (rid,))
    run = q1("SELECT n_total FROM eval_runs WHERE id=?", (rid,)) or {}
    n = len(rows)
    acc = lambda rs: _pct(sum(r["is_correct"] for r in rs), len(rs))
    by_diff = {d: acc([r for r in rows if r["difficulty"] == d]) for d in ("easy", "medium", "hard")}
    answerable = [r for r in rows if not r["is_unanswerable"]]
    by_dom = {d: acc([r for r in answerable if r["domain"] == d]) for d in ("chart", "document", "spatial")}
    by_dom["unanswerable"] = acc([r for r in rows if r["is_unanswerable"]])
    n_by_dom = {d: sum(1 for r in answerable if r["domain"] == d) for d in ("chart", "document", "spatial")}
    n_by_dom["unanswerable"] = sum(1 for r in rows if r["is_unanswerable"])
    fails = Counter(r["failure_category"] for r in rows if not r["is_correct"])
    pairs = defaultdict(dict)
    for r in rows:
        if r["counterfactual_pair_id"]:
            pairs[r["counterfactual_pair_id"]][r["counterfactual_role"]] = r["is_correct"]
    full = [p for p in pairs.values() if "A" in p and "B" in p]
    diag = [r for r in rows if r["stage1_correct"] is not None]
    n_total = run.get("n_total") or n
    return dict(n_tasks=n, n_total=n_total, coverage=_pct(n, n_total), n_correct=sum(r["is_correct"] for r in rows),
                overall_acc=acc(rows), by_difficulty=by_diff, by_domain=by_dom, n_by_domain=n_by_dom,
                failure_breakdown=dict(fails), n_failed=sum(fails.values()),
                n_blocked=sum(1 for r in rows if r["blocked_reason"]),
                counterfactual_pairs=len(full), counterfactual_pair_acc=_pct(sum(1 for p in full if p["A"] and p["B"]), len(full)),
                counterfactual_flip_failures=sum(1 for p in full if p["A"] and not p["B"]),
                abstention_acc=by_dom["unanswerable"], avg_latency_ms=round(sum(r["latency_ms"] or 0 for r in rows) / n) if n else None,
                tokens_used=sum(r["tokens_used"] or 0 for r in rows), cache_hits=sum(r["cached"] for r in rows),
                stage1_pass_rate=_pct(sum(r["stage1_correct"] for r in diag), len(diag)),
                stage2_pass_rate=_pct(sum(r["stage2_correct"] for r in diag), len(diag)))
