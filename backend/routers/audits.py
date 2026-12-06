"""Human validation sampler: blind queue of auto-accepted tasks -> VALID/FLAWED -> audit precision certificate."""
from __future__ import annotations
import json, random
from ..database import ex, now, q, q1
from . import FileResult, HTTPError, image_url, route

REASONS = ["Overlap", "Ambiguous", "Unreadable", "Wrong ground truth", "Other"]


@route("GET", "/api/audits/queue")
def audit_queue(dataset_id: str, n: int = 30, seed: int = 7, reviewer: str = "reviewer"):
    rows = q("SELECT id, task_id, dataset_id, image_path, spec_json, domain, difficulty FROM tasks WHERE dataset_id=? AND audit_passed=1 ORDER BY id", (dataset_id,))
    pick = random.Random(int(seed)).sample(rows, min(int(n), len(rows)))
    done = {r["task_id"]: r for r in q("SELECT * FROM human_audits WHERE dataset_id=? AND reviewer_name=?", (dataset_id, reviewer))}
    out = []
    for r in pick:   # audit metadata deliberately hidden (blind review)
        s = json.loads(r["spec_json"])
        out.append(dict(id=r["id"], task_id=r["task_id"], domain=r["domain"], difficulty=r["difficulty"], image_url=image_url(r["dataset_id"], r["image_path"]),
                        question=s["question"], ground_truth=s["ground_truth"], verdict=(done.get(r["id"]) or {}).get("verdict"),
                        reason=(done.get(r["id"]) or {}).get("reason"), notes=(done.get(r["id"]) or {}).get("notes")))
    return dict(items=out, reasons=REASONS)


@route("POST", "/api/audits")
def post_audit(body: dict):
    tid, verdict = body.get("task_id"), str(body.get("verdict", "")).upper()
    t = q1("SELECT dataset_id FROM tasks WHERE id=?", (tid,))
    if not t or verdict not in ("VALID", "FLAWED"):
        raise HTTPError(400, "task_id and verdict VALID|FLAWED required")
    reviewer = str(body.get("reviewer_name") or "reviewer")[:60]
    ex("DELETE FROM human_audits WHERE task_id=? AND reviewer_name=?", (tid, reviewer))
    ex("INSERT INTO human_audits (task_id,dataset_id,reviewer_name,verdict,reason,notes,created_at) VALUES (?,?,?,?,?,?,?)",
       (tid, t["dataset_id"], reviewer, verdict, body.get("reason"), str(body.get("notes") or "")[:500], now()))
    return audit_summary(t["dataset_id"])


@route("GET", "/api/audits/summary")
def audit_summary(dataset_id: str):
    rows = q("SELECT * FROM human_audits WHERE dataset_id=? ORDER BY created_at", (dataset_id,))
    v = sum(r["verdict"] == "VALID" for r in rows)
    reasons = {}
    for r in rows:
        if r["verdict"] == "FLAWED":
            reasons[r["reason"] or "Other"] = reasons.get(r["reason"] or "Other", 0) + 1
    return dict(dataset_id=dataset_id, reviewed=len(rows), valid=v, flawed=len(rows) - v,
                precision=round(100 * v / len(rows), 1) if rows else None, flaw_reasons=reasons,
                reviewers=sorted({r["reviewer_name"] for r in rows}), audits=rows)


@route("GET", "/api/audits/certificate")
def audit_certificate(dataset_id: str, fmt: str = "md"):
    s = audit_summary(dataset_id)
    ds = q1("SELECT * FROM datasets WHERE id=?", (dataset_id,))
    if not ds:
        raise HTTPError(404, "dataset not found")
    if fmt == "json":
        return FileResult(json.dumps(dict(dataset=dict(ds), human_audit=s, generated_at=now()), indent=2).encode(), "application/json", f"audit_certificate_{dataset_id}.json")
    flawed = [a for a in s["audits"] if a["verdict"] == "FLAWED"]
    md = [f"# VisProbe Human Audit Certificate", "", f"- Dataset: `{dataset_id}` (seed {ds['seed']})",
          f"- Automated gate: {ds['total_accepted']} accepted / {ds['total_rejected']} auto-rejected",
          f"- Human-reviewed sample: {s['reviewed']} tasks by {', '.join(s['reviewers']) or '-'}",
          f"- **Human-verified precision: {s['valid']}/{s['reviewed']} = {s['precision']}%**" if s["reviewed"] else "- No reviews yet",
          f"- Generated: {now()}", "", "## Flawed samples", ""]
    md += [f"- `{a['task_id']}` - {a['reason'] or 'Other'}: {a['notes'] or ''}" for a in flawed] or ["- none"]
    return FileResult("\n".join(md).encode(), "text/markdown", f"audit_certificate_{dataset_id}.md")
