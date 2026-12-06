"""SQLite access: one short-lived connection per call, WAL + busy_timeout so worker writes never block UI reads."""
from __future__ import annotations
import datetime as dt, json, shutil, sqlite3
from contextlib import contextmanager
from typing import Any, Dict, List
from . import config
from .models import DDL, MIGRATIONS


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def connect(path=None) -> sqlite3.Connection:
    c = sqlite3.connect(str(path or config.DB_PATH), timeout=5, check_same_thread=False)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL;")
    c.execute("PRAGMA busy_timeout=5000;")
    return c


@contextmanager
def tx(path=None):
    c = connect(path)
    try:
        yield c
        c.commit()
    finally:
        c.close()


def init_db() -> bool:
    """Create/migrate the schema. On first start (no DB file yet) import the real benchmark bundle - only if
    artifacts/benchmark/visprobe_benchmark.db exists. Returns True if it was imported."""
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    imported = False
    if not config.DB_PATH.exists() and config.BENCHMARK_DB.exists():
        shutil.copy(config.BENCHMARK_DB, config.DB_PATH)
        imported = True
    with tx() as c:
        c.executescript(DDL)
        for table, col, typ in MIGRATIONS:
            if col not in {r[1] for r in c.execute(f"PRAGMA table_info({table})")}:
                c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")
        # a run that was executing when the process died is resumable from its next unfinished task
        c.execute("UPDATE eval_runs SET status='paused', error='interrupted by server restart - press Resume', "
                  "current_task=NULL WHERE status IN ('running','queued')")
    return imported


def q(sql: str, args=()) -> List[Dict[str, Any]]:
    with tx() as c:
        return [dict(r) for r in c.execute(sql, args).fetchall()]


def q1(sql: str, args=()):
    r = q(sql, args)
    return r[0] if r else None


def ex(sql: str, args=()):
    with tx() as c:
        c.execute(sql, args)


def exmany(sql: str, rows):
    with tx() as c:
        c.executemany(sql, rows)


def insert_tasks(dataset_id: str, specs: List[dict]):
    exmany("INSERT OR REPLACE INTO tasks VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", [
        (f"{dataset_id}:{s['task_id']}", s["task_id"], dataset_id, s["domain"], s["difficulty"], s["task_type"],
         int(s["is_counterfactual"]), s["counterfactual_pair_id"], s["counterfactual_role"], int(s["is_unanswerable"]),
         json.dumps(s), s["image_path"], s["image_sha256"], int(s["audit_record"]["passed"]),
         s["audit_record"]["rejection_reason"], s["audit_record"].get("failed_layer")) for s in specs])
