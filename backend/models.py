"""SQLite schema (plain sqlite3 - zero ORM dependency, WAL mode, immutable run logs)."""
DDL = """
CREATE TABLE IF NOT EXISTS datasets (
  id TEXT PRIMARY KEY, name TEXT, seed INTEGER, config_json TEXT, total_requested INTEGER DEFAULT 0,
  total_accepted INTEGER DEFAULT 0, total_rejected INTEGER DEFAULT 0, status TEXT DEFAULT 'running',
  progress_pct REAL DEFAULT 0, manifest_json TEXT, error TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS tasks (
  id TEXT PRIMARY KEY, task_id TEXT, dataset_id TEXT REFERENCES datasets(id), domain TEXT, difficulty TEXT, task_type TEXT,
  is_counterfactual INTEGER, counterfactual_pair_id TEXT, counterfactual_role TEXT, is_unanswerable INTEGER,
  spec_json TEXT, image_path TEXT, image_sha256 TEXT, audit_passed INTEGER, rejection_reason TEXT, failed_layer INTEGER);
CREATE INDEX IF NOT EXISTS ix_tasks_ds ON tasks(dataset_id, audit_passed);
CREATE TABLE IF NOT EXISTS eval_runs (
  id TEXT PRIMARY KEY, dataset_id TEXT REFERENCES datasets(id), model_name TEXT, provider TEXT, temperature REAL,
  enable_diagnostics INTEGER, status TEXT, progress_pct REAL DEFAULT 0, summary_metrics_json TEXT, error TEXT,
  created_at TEXT, finished_at TEXT, task_limit INTEGER, n_total INTEGER DEFAULT 0, n_done INTEGER DEFAULT 0,
  n_errors INTEGER DEFAULT 0, current_task TEXT, errors_json TEXT, started_at TEXT,
  session_start_done INTEGER DEFAULT 0, updated_at TEXT);
CREATE TABLE IF NOT EXISTS eval_results (
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT REFERENCES eval_runs(id), task_id TEXT REFERENCES tasks(id),
  raw_response TEXT, parsed_answer TEXT, is_correct INTEGER, latency_ms INTEGER, tokens_used INTEGER,
  failure_category TEXT, stage1_perception_response TEXT, stage1_correct INTEGER,
  stage2_reasoning_response TEXT, stage2_correct INTEGER, cached INTEGER DEFAULT 0,
  raw_api_json TEXT, blocked_reason TEXT);
CREATE INDEX IF NOT EXISTS ix_res_run ON eval_results(run_id);
CREATE TABLE IF NOT EXISTS human_audits (
  id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT REFERENCES tasks(id), dataset_id TEXT, reviewer_name TEXT,
  verdict TEXT CHECK (verdict IN ('VALID','FLAWED')), reason TEXT, notes TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS vlm_cache (
  key TEXT PRIMARY KEY, model_id TEXT, image_hash TEXT, prompt_hash TEXT, response TEXT, latency_ms INTEGER,
  tokens INTEGER, created_at TEXT, api_json TEXT, blocked TEXT);
"""

# Columns added after the first schema version: (table, column, type). init_db() adds any that are missing,
# so databases created by older builds keep working.
MIGRATIONS = [
    ("eval_runs", "task_limit", "INTEGER"), ("eval_runs", "n_total", "INTEGER DEFAULT 0"),
    ("eval_runs", "n_done", "INTEGER DEFAULT 0"), ("eval_runs", "n_errors", "INTEGER DEFAULT 0"),
    ("eval_runs", "current_task", "TEXT"), ("eval_runs", "errors_json", "TEXT"), ("eval_runs", "started_at", "TEXT"),
    ("eval_runs", "session_start_done", "INTEGER DEFAULT 0"), ("eval_runs", "updated_at", "TEXT"),
    ("eval_results", "raw_api_json", "TEXT"), ("eval_results", "blocked_reason", "TEXT"),
    ("vlm_cache", "api_json", "TEXT"), ("vlm_cache", "blocked", "TEXT"),
]
