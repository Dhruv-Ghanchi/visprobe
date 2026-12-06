from __future__ import annotations
import io, json, re, uuid, zipfile
from .. import config
from ..database import ex, insert_tasks, now, q, q1
from ..runner import EXECUTOR
from . import FileResult, HTTPError, image_url, route
from engine.factory import generate_dataset


def _ds(row):
    row = dict(row)
    row["config"] = json.loads(row.pop("config_json") or "{}")
    m = json.loads(row.pop("manifest_json") or "{}")
    m.pop("image_sha256", None)
    row["manifest"] = m
    return row


def task_row(t, with_spec=False):
    spec = json.loads(t["spec_json"])
    out = dict(id=t["id"], task_id=t["task_id"], dataset_id=t["dataset_id"], domain=t["domain"], difficulty=t["difficulty"],
               task_type=t["task_type"], is_counterfactual=bool(t["is_counterfactual"]), counterfactual_pair_id=t["counterfactual_pair_id"],
               counterfactual_role=t["counterfactual_role"], is_unanswerable=bool(t["is_unanswerable"]),
               image_url=image_url(t["dataset_id"], t["image_path"]), question=spec["question"], ground_truth=spec["ground_truth"],
               audit_passed=bool(t["audit_passed"]), rejection_reason=t["rejection_reason"], failed_layer=t["failed_layer"],
               mutation=spec.get("mutation"), violations=spec["audit_record"].get("violations", []))
    if with_spec:
        out["spec"] = spec
    return out


@route("GET", "/api/datasets")
def list_datasets():
    return [_ds(r) for r in q("SELECT * FROM datasets ORDER BY created_at DESC")]


def _generate_job(ds_id, cfg):
    try:
        res = generate_dataset(ds_id, str(config.DATASETS_DIR / ds_id), seed=cfg["seed"], n_per=cfg["n_per"],
                               include_cf=cfg["include_cf"], include_unans=cfg["include_unans"],
                               progress=lambda p: ex("UPDATE datasets SET progress_pct=? WHERE id=?", (round(p * 100, 1), ds_id)))
        insert_tasks(ds_id, res["accepted"] + res["rejected"])
        m = res["manifest"]
        ex("UPDATE datasets SET status='completed', progress_pct=100, total_accepted=?, total_rejected=?, manifest_json=? WHERE id=?",
           (m["total_accepted"], m["total_rejected"], json.dumps(m), ds_id))
    except Exception as e:
        ex("UPDATE datasets SET status='failed', error=? WHERE id=?", (f"{type(e).__name__}: {e}"[:500], ds_id))


@route("POST", "/api/datasets")
def create_dataset(body: dict):
    name = str(body.get("name") or "dataset").strip()[:60]
    cfg = dict(seed=int(body.get("seed", 42)), n_per=max(1, min(50, int(body.get("n_per", 5)))),
               include_cf=bool(body.get("include_cf", True)), include_unans=bool(body.get("include_unans", True)))
    ds_id = f"{re.sub(r'[^a-z0-9]+', '_', name.lower()).strip('_') or 'ds'}_{uuid.uuid4().hex[:6]}"
    ex("INSERT INTO datasets (id,name,seed,config_json,total_requested,status,progress_pct,created_at) VALUES (?,?,?,?,?,?,?,?)",
       (ds_id, name, cfg["seed"], json.dumps(cfg), cfg["n_per"] * 9, "running", 0, now()))
    EXECUTOR.submit(_generate_job, ds_id, cfg)
    return get_dataset(ds_id)


@route("GET", "/api/datasets/{dataset_id}")
def get_dataset(dataset_id: str):
    r = q1("SELECT * FROM datasets WHERE id=?", (dataset_id,))
    if not r:
        raise HTTPError(404, "dataset not found")
    out = _ds(r)
    out["breakdown"] = q("""SELECT domain, difficulty, SUM(audit_passed) accepted, SUM(1-audit_passed) rejected,
                            SUM(is_counterfactual*audit_passed) counterfactual, SUM(is_unanswerable*audit_passed) unanswerable
                            FROM tasks WHERE dataset_id=? GROUP BY domain, difficulty
                            ORDER BY domain, CASE difficulty WHEN 'easy' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END""", (dataset_id,))
    return out


@route("GET", "/api/datasets/{dataset_id}/tasks")
def dataset_tasks(dataset_id: str, status: str = "accepted", domain: str = None, difficulty: str = None):
    sql, args = "SELECT * FROM tasks WHERE dataset_id=?", [dataset_id]
    if status in ("accepted", "rejected"):
        sql += " AND audit_passed=?"; args.append(1 if status == "accepted" else 0)
    for col, v in (("domain", domain), ("difficulty", difficulty)):
        if v:
            sql += f" AND {col}=?"; args.append(v)
    return [task_row(t) for t in q(sql + " ORDER BY task_id", args)]


@route("GET", "/api/tasks/{task_uid}")
def get_task(task_uid: str):
    t = q1("SELECT * FROM tasks WHERE id=?", (task_uid,))
    if not t:
        raise HTTPError(404, "task not found")
    out = task_row(t, with_spec=True)
    out["results"] = q("""SELECT r.*, e.model_name FROM eval_results r JOIN eval_runs e ON e.id=r.run_id WHERE r.task_id=?
                          ORDER BY e.created_at""", (task_uid,))
    if t["counterfactual_pair_id"]:
        twin = q1("SELECT id FROM tasks WHERE counterfactual_pair_id=? AND dataset_id=? AND id<>? AND audit_passed=1",
                  (t["counterfactual_pair_id"], t["dataset_id"], task_uid))
        out["twin_id"] = twin["id"] if twin else None
    return out


@route("GET", "/api/datasets/{dataset_id}/export")
def export_dataset(dataset_id: str):
    root = config.DATASETS_DIR / dataset_id
    if not root.exists():
        raise HTTPError(404, "dataset files not found")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(root.rglob("*")):
            if p.is_file():
                z.write(p, f"{dataset_id}/{p.relative_to(root)}")
    return FileResult(buf.getvalue(), "application/zip", f"{dataset_id}.zip")
