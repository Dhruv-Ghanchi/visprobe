"""Runtime edge cases + end-to-end API handlers, against a local stub of the Gemini / OpenRouter HTTP APIs."""
import json, shutil, sqlite3
import pytest
from backend import config, vlm_client
from backend.database import connect, ex, init_db, insert_tasks, now, q, q1
from backend.runner import compute_metrics, create_run, execute_run
from backend.vlm_client import CacheMiss, QuotaExhausted, TransientError, VLMClient, VLMError, _post
from engine.factory import generate_dataset
from tests.stub_api import ANSWER, StubAPI, gemini_reply, openai_reply

init_db()


@pytest.fixture(scope="module")
def stub():
    s = StubAPI()
    yield s
    s.close()


@pytest.fixture
def api(stub, monkeypatch):
    """Point every provider at the stub server with dummy keys."""
    stub.reset()
    monkeypatch.setattr(config, "GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setattr(config, "GEMINI_BASE_URL", stub.url + "/v1beta")
    monkeypatch.setattr(config, "OPENROUTER_API_KEY", "test-openrouter-key")
    monkeypatch.setattr(config, "OPENROUTER_BASE_URL", stub.url + "/api/v1")
    monkeypatch.setattr(config, "OPENROUTER_MODELS", ["acme/e2e:free", "acme/quota:free", "acme/flaky:free", "acme/block:free"])
    monkeypatch.setattr(config, "CUSTOM_VLM_BASE_URL", "")
    monkeypatch.setattr(config, "NVIDIA_API_KEY", "test-nvidia-key")
    monkeypatch.setattr(config, "NVIDIA_BASE_URL", stub.url + "/nv/v1")
    monkeypatch.setattr(config, "NVIDIA_MODELS", ["acme/vision-big"])
    monkeypatch.setattr(config, "GROQ_API_KEY", "test-groq-key")
    monkeypatch.setattr(config, "GROQ_BASE_URL", stub.url + "/groq/openai/v1")
    monkeypatch.setattr(config, "GROQ_MODELS", ["acme/vision-fast"])
    monkeypatch.setattr(config, "VLM_FALLBACK", True)
    monkeypatch.setattr(config, "VLM_FALLBACKS", "")          # tests that need a fallback set their own
    monkeypatch.setattr(config, "VLM_MODE", "live")
    vlm_client._QUOTA_HIT.clear()
    return stub


def test_sqlite_wal_and_busy_timeout():
    c = connect()
    assert c.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
    assert c.execute("PRAGMA busy_timeout").fetchone()[0] == 5000
    c.close()


# --------------------------------------------------------------------------------------------- transport
def test_backoff_on_429_and_503_honours_retry_after(api):
    seq = iter([(429, {"error": {"code": 429, "message": "rate limited upstream"}}),
                (503, {"error": {"code": 503, "message": "overloaded"}}, {"Retry-After": "0.25"})])
    api.script = lambda req: next(seq, None)
    slept = []
    r = _post(api.url + "/api/v1/chat/completions", {"messages": [{"content": [{"type": "text", "text": "x"}]}]}, {}, "t", sleep=slept.append)
    assert r["choices"][0]["message"]["content"] == ANSWER
    assert slept == [1, 0.25] and len(api.posts()) == 3


def test_retries_exhausted_raise_transient(api):
    api.script = lambda req: (503, {"error": {"code": 503, "message": "down"}})
    slept = []
    with pytest.raises(TransientError):
        _post(api.url + "/api/v1/chat/completions", {}, {}, "t", sleep=slept.append)
    assert slept == [1, 2, 4] and len(api.posts()) == 4


def test_daily_quota_is_not_retried(api):
    api.script = lambda req: (429, {"error": {"code": 429, "message": "Rate limit exceeded: free-models-per-day"}},
                              {"X-RateLimit-Reset": "1767225600000"})
    with pytest.raises(QuotaExhausted):
        _post(api.url + "/api/v1/chat/completions", {}, {}, "t", sleep=lambda s: pytest.fail("must not retry"))
    assert len(api.posts()) == 1


def test_permanent_error_and_200_error_body(api):
    api.script = lambda req: (400, {"error": {"code": 400, "message": "image too large"}})
    with pytest.raises(VLMError, match="400"):
        _post(api.url + "/api/v1/chat/completions", {}, {}, "t")
    api.script = lambda req: (200, {"error": {"code": 402, "message": "insufficient credits"}})
    with pytest.raises(QuotaExhausted):
        _post(api.url + "/api/v1/chat/completions", {}, {}, "t")


# --------------------------------------------------------------------------------------------- providers
def test_gemini_request_shape_and_parsing(api):
    r = VLMClient().complete("gemini-2.5-flash", "How many?", image_bytes=b"\x89PNG-fake", kind="main")
    assert r["text"] == ANSWER and r["tokens"] == 19 and not r["cached"] and r["blocked"] is None
    req = api.posts()[-1]
    assert req["path"] == "/v1beta/models/gemini-2.5-flash:generateContent" and req["headers"]["x-goog-api-key"] == "test-gemini-key"
    body = req["body"]
    assert body["contents"][0]["parts"][0]["inline_data"]["mime_type"] == "image/png"
    assert body["generationConfig"]["temperature"] == 0 and body["generationConfig"]["thinkingConfig"]["thinkingBudget"] == 0
    assert json.loads(r["api_json"])["usageMetadata"]["totalTokenCount"] == 19


def test_gemini_safety_block_and_empty_candidates(api):
    api.script = lambda req: (200, {"promptFeedback": {"blockReason": "SAFETY"}, "usageMetadata": {"totalTokenCount": 3}})
    r = VLMClient().complete("gemini-2.5-flash", "blocked prompt", image_bytes=b"img1")
    assert r["blocked"] == "prompt blocked: SAFETY" and r["text"] == ""
    api.script = lambda req: (200, {"candidates": [{"finishReason": "SAFETY", "content": {"parts": []}}]})
    r = VLMClient().complete("gemini-2.5-flash", "empty candidate", image_bytes=b"img1")
    assert "finishReason=SAFETY" in r["blocked"]
    api.script = lambda req: (200, {"candidates": []})
    assert VLMClient().complete("gemini-2.5-flash", "no candidates", image_bytes=b"img1")["blocked"] == "no candidates returned"


def test_openrouter_request_shape_and_content_filter(api):
    r = VLMClient().complete("acme/e2e:free", "Which bar?", image_bytes=b"png-bytes")
    req = api.posts()[-1]
    assert req["path"] == "/api/v1/chat/completions" and req["headers"]["authorization"] == "Bearer test-openrouter-key"
    user = req["body"]["messages"][1]["content"]
    assert user[1]["image_url"]["url"].startswith("data:image/png;base64,") and req["body"]["model"] == "acme/e2e:free"
    assert r["text"] == ANSWER and r["tokens"] == 17
    api.script = lambda req: (200, openai_reply("", finish="content_filter"))
    assert "content_filter" in VLMClient().complete("acme/e2e:free", "filtered", image_bytes=b"png-bytes")["blocked"]


def test_cache_hit_and_replay_mode(api):
    c = VLMClient(mode="live")
    a = c.complete("acme/e2e:free", "cache me?", image_bytes=b"img-cache")
    b = c.complete("acme/e2e:free", "cache me?", image_bytes=b"img-cache")
    assert not a["cached"] and b["cached"] and len(api.posts()) == 1 and b["api_json"] == a["api_json"]
    assert VLMClient(mode="replay").complete("acme/e2e:free", "cache me?", image_bytes=b"img-cache")["cached"]
    with pytest.raises(CacheMiss):
        VLMClient(mode="replay").complete("acme/e2e:free", "other prompt", image_bytes=b"img-cache")
    assert len(api.posts()) == 1


def test_custom_openai_compatible_provider(api, monkeypatch):
    monkeypatch.setattr(config, "CUSTOM_VLM_BASE_URL", api.url + "/local/v1")
    monkeypatch.setattr(config, "CUSTOM_VLM_MODELS", ["llava:13b"])
    monkeypatch.setattr(config, "CUSTOM_VLM_API_KEY", "")
    assert any(m["id"] == "custom:llava:13b" and m["available"] for m in vlm_client.model_catalog())
    r = VLMClient().complete("custom:llava:13b", "q", image_bytes=b"x")
    req = api.posts()[-1]
    assert req["path"] == "/local/v1/chat/completions" and req["body"]["model"] == "llava:13b" and "authorization" not in req["headers"]
    assert r["text"] == ANSWER


def test_nvidia_and_groq_are_openai_compatible_providers(api):
    ids = {m["id"]: m for m in vlm_client.model_catalog()}
    assert ids["nvidia:acme/vision-big"]["available"] and ids["groq:acme/vision-fast"]["available"]
    VLMClient().complete("nvidia:acme/vision-big", "q", image_bytes=b"nv")
    VLMClient().complete("groq:acme/vision-fast", "q", image_bytes=b"gq")
    nv, gq = api.posts()[-2:]
    assert nv["path"] == "/nv/v1/chat/completions" and nv["body"]["model"] == "acme/vision-big"
    assert nv["headers"]["authorization"] == "Bearer test-nvidia-key"
    assert gq["path"] == "/groq/openai/v1/chat/completions" and gq["body"]["model"] == "acme/vision-fast"
    assert gq["headers"]["user-agent"] == "VisProbe/1.0"          # Groq's Cloudflare front rejects urllib's default UA


def _daily_quota_on_openrouter(req):
    if req["path"].startswith("/api/v1/"):
        return 429, {"error": {"code": 429, "message": "Rate limit exceeded: free-models-per-day"}}


def test_quota_exhausted_falls_back_to_same_model_on_other_provider(api, monkeypatch):
    monkeypatch.setattr(config, "VLM_FALLBACKS", "acme/quota:free=>nvidia:acme/vision-big")
    api.script = _daily_quota_on_openrouter
    r = VLMClient().complete("acme/quota:free", "q", image_bytes=b"fb-1")
    assert r["text"] == ANSWER and r["blocked"] is None
    route = json.loads(r["api_json"])["x_visprobe_route"]
    assert route["requested"] == "acme/quota:free" and route["served_by"] == "nvidia:acme/vision-big" and route["provider"] == "nvidia"
    assert "free-models-per-day" in route["why"][0]
    assert [p["path"] for p in api.posts()] == ["/api/v1/chat/completions", "/nv/v1/chat/completions"]
    # the exhausted provider is skipped for the cooldown: the next call goes straight to the fallback
    VLMClient().complete("acme/quota:free", "q", image_bytes=b"fb-2")
    assert api.posts()[-1]["path"] == "/nv/v1/chat/completions" and len(api.posts()) == 3


def test_without_fallback_quota_still_pauses(api, monkeypatch):
    api.script = _daily_quota_on_openrouter
    with pytest.raises(vlm_client.QuotaExhausted):
        VLMClient().complete("acme/quota:free", "q", image_bytes=b"nofb")
    monkeypatch.setattr(config, "VLM_FALLBACKS", "acme/quota:free=>nvidia:acme/vision-big")
    monkeypatch.setattr(config, "VLM_FALLBACK", False)               # switched off -> no fallback either
    with pytest.raises(vlm_client.QuotaExhausted):
        VLMClient().complete("acme/quota:free", "q", image_bytes=b"nofb2")


def test_fallback_quota_also_exhausted_raises_quota(api, monkeypatch):
    monkeypatch.setattr(config, "VLM_FALLBACKS", "acme/quota:free=>nvidia:acme/vision-big")
    api.script = lambda req: (402, {"error": {"code": 402, "message": "credits exhausted"}})
    with pytest.raises(vlm_client.QuotaExhausted):
        VLMClient().complete("acme/quota:free", "q", image_bytes=b"both")


def test_openrouter_discovery_keeps_only_free_vision_text_models(api):
    found = vlm_client.discover_openrouter_models()
    assert [m["id"] for m in found] == ["acme/vision-free:free", "acme/vision-zero"]
    ids = [m["id"] for m in vlm_client.model_catalog()]
    assert "acme/vision-free:free" in ids and "acme/e2e:free" in ids          # discovered + configured extras
    assert vlm_client.discovery_state()["count"] == 2
    vlm_client._DISCOVERED.update(models=[], error=None)


def test_check_provider_makes_one_real_call(api):
    from backend.routers import evaluations as E
    res = E.test_provider_connection("gemini")
    assert res["ok"] and res["model"] == config.GEMINI_MODELS[0] and res["reply"] == ANSWER and len(api.posts()) == 1
    api.script = lambda req: (401, {"error": {"code": 401, "message": "invalid key"}})
    bad = E.test_provider_connection("openrouter")
    assert not bad["ok"] and "401" in bad["error"]


# --------------------------------------------------------------------------------------------- no keys
def test_no_keys_honest_empty_state(monkeypatch, dataset):
    from backend.routers import HTTPError, evaluations as E
    for k in ("GEMINI_API_KEY", "OPENROUTER_API_KEY", "NVIDIA_API_KEY", "GROQ_API_KEY", "CUSTOM_VLM_BASE_URL"):
        monkeypatch.setattr(config, k, "")
    monkeypatch.setattr(config, "OPENROUTER_MODELS", ["acme/e2e:free"])
    monkeypatch.setattr(config, "VLM_MODE", "live")
    h = E.health()
    assert h["any_provider"] is False and not any(h["providers"].values())
    assert not any(m["available"] for m in E.list_models())
    with pytest.raises(HTTPError) as e:
        E.create_eval(dict(dataset_id=dataset, model="acme/e2e:free"))
    assert "OPENROUTER_API_KEY" in e.value.detail
    assert "not configured" in E.test_provider_connection("gemini")["error"]
    with pytest.raises(VLMError):
        VLMClient().call("acme/e2e:free", "q")
    # dataset generation + audit lab need no keys
    from backend.routers import audits as A
    assert A.audit_queue(dataset, n=3)["items"]


# --------------------------------------------------------------------------------------------- runner / e2e
@pytest.fixture(scope="module")
def dataset():
    ds = "itest"
    out = config.DATASETS_DIR / ds
    res = generate_dataset(ds, str(out), seed=5, n_per=2)
    m = res["manifest"]
    ex("INSERT OR REPLACE INTO datasets (id,name,seed,config_json,total_requested,total_accepted,total_rejected,status,progress_pct,"
       "manifest_json,error,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
       (ds, ds, 5, "{}", 18, m["total_accepted"], m["total_rejected"], "completed", 100, json.dumps(m), None, now()))
    insert_tasks(ds, res["accepted"] + res["rejected"])
    yield ds
    shutil.rmtree(out, ignore_errors=True)


def test_end_to_end_run_and_handlers(api, dataset):
    from backend.routers import FileResult, audits as A, datasets as R, evaluations as E
    rid = create_run(dataset, "acme/e2e:free", True)
    execute_run(rid)
    run = E.get_eval(rid)
    n_acc = R.get_dataset(dataset)["total_accepted"]
    assert run["status"] == "completed" and run["n_done"] == run["n_total"] == n_acc and run["n_errors"] == 0
    s = run["summary"]
    assert s["n_tasks"] == n_acc and s["coverage"] == 100.0 and s["n_correct"] + s["n_failed"] == s["n_tasks"]
    rows = q("SELECT * FROM eval_results WHERE run_id=?", (rid,))
    assert len({r["task_id"] for r in rows}) == len(rows) == n_acc
    for r in rows:   # every number traces back to a stored API response
        assert json.loads(r["raw_api_json"])["choices"][0]["message"]["content"] == r["raw_response"]
        if r["is_correct"]:
            assert r["failure_category"] == "NONE"
        elif r["failure_category"] in ("PERCEPTION_ERROR", "REASONING_ERROR", "COMPOUND_ERROR"):
            assert r["stage1_perception_response"] == "{}" and r["stage1_correct"] == 0 and r["stage2_correct"] is not None
    assert any(r["stage1_correct"] is not None for r in rows), "2-stage probe never ran"
    kinds = {StubAPI.kind(p) for p in api.posts()}
    assert kinds == {"main", "perception", "reasoning"}
    # a second run of the same model costs zero API calls and reproduces the metrics exactly
    n_calls = len(api.posts())
    rid2 = create_run(dataset, "acme/e2e:free", True); execute_run(rid2)
    s2 = compute_metrics(rid2)
    assert len(api.posts()) == n_calls and s2["cache_hits"] == s2["n_tasks"] and s2["overall_acc"] == s["overall_acc"]
    ov = E.overview(dataset)
    assert ov["kpis"]["accepted"] > 0 and ov["runs"] and ov["runs"][0]["summary"]["n_tasks"] == n_acc
    assert E.inspector(dataset, rid, outcome="failed")
    csv_out = E.export_eval(rid, "csv")
    assert isinstance(csv_out, FileResult) and b"raw_response" in csv_out.content and isinstance(R.export_dataset(dataset), FileResult)
    queue = A.audit_queue(dataset, n=5)["items"]
    assert len(queue) == 5 and "audit_record" not in queue[0]           # blind review
    assert [x["id"] for x in A.audit_queue(dataset, n=5)["items"]] == [x["id"] for x in queue]   # seeded: same queue every time
    A.post_audit(dict(task_id=queue[0]["id"], verdict="VALID", reviewer_name="t"))
    summ = A.post_audit(dict(task_id=queue[1]["id"], verdict="FLAWED", reason="Ambiguous", reviewer_name="t"))
    assert summ["reviewed"] == 2 and summ["precision"] == 50.0
    assert b"precision" in A.audit_certificate(dataset, "md").content
    t = R.get_task(queue[0]["id"])
    assert t["spec"]["ground_truth"] and t["results"] and t["results"][0]["raw_api_json"]


def test_quota_pause_and_resume_without_duplicates(api, dataset):
    from backend.routers import evaluations as E
    state = {"ok": 0}

    def quota_after_3(req):
        if StubAPI.kind(req) == "main":
            if state["ok"] >= 3:
                return 429, {"error": {"code": 429, "message": "Rate limit exceeded: free-models-per-day. Add credits"}}
            state["ok"] += 1
        return None
    api.script = quota_after_3
    rid = create_run(dataset, "acme/quota:free", False)
    execute_run(rid)
    run = E.get_eval(rid)
    assert run["status"] == "paused_quota" and "quota" in run["error"] and run["n_done"] == 3 and run["summary"]["n_tasks"] == 3
    partial = next(r for r in E.overview(dataset)["runs"] if r["id"] == rid)   # partial runs are listed with their coverage
    assert partial["summary"]["coverage"] == round(100 * 3 / run["n_total"], 1)
    api.script = None                                                          # quota reset (next day)
    execute_run(rid)
    run = E.get_eval(rid)
    assert run["status"] == "completed" and run["n_done"] == run["n_total"]
    assert q1("SELECT COUNT(*) n, COUNT(DISTINCT task_id) d FROM eval_results WHERE run_id=?", (rid,)) == dict(n=run["n_total"], d=run["n_total"])


def test_per_task_errors_leave_run_incomplete_then_resume(api, dataset):
    from backend.routers import evaluations as E
    hit = {"n": 0}

    def first_two_fail(req):
        hit["n"] += 1
        return (400, {"error": {"code": 400, "message": "Provider returned error"}}) if hit["n"] <= 2 else None
    api.script = first_two_fail
    rid = create_run(dataset, "acme/flaky:free", False)
    execute_run(rid)
    run = E.get_eval(rid)
    assert run["status"] == "incomplete" and run["n_errors"] == 2 and len(run["errors"]) == 2 and run["n_done"] == run["n_total"] - 2
    assert "400" in run["errors"][0]["error"]
    execute_run(rid)
    assert E.get_eval(rid)["status"] == "completed"


def test_blocked_response_is_format_error_with_reason(api, dataset):
    api.script = lambda req: (200, openai_reply("", finish="content_filter"))
    rid = create_run(dataset, "acme/block:free", True, limit=2)
    execute_run(rid)
    rows = q("SELECT * FROM eval_results WHERE run_id=?", (rid,))
    assert len(rows) == 2 and all(r["failure_category"] == "FORMAT_ERROR" and "content_filter" in r["blocked_reason"] for r in rows)
    assert all(r["stage1_correct"] is None for r in rows)          # no probe on blocked answers
    assert compute_metrics(rid)["n_blocked"] == 2


def test_task_order_is_domain_mixed_and_shared(dataset):
    from backend.runner import run_tasks
    order = [t["id"] for t in run_tasks(dict(dataset_id=dataset, task_limit=None))]
    assert order == [t["id"] for t in run_tasks(dict(dataset_id=dataset, task_limit=None))]
    first9 = {json.loads(t["spec_json"])["domain"] for t in run_tasks(dict(dataset_id=dataset, task_limit=9))}
    assert len(first9) >= 2


def test_counterfactual_twins_are_evaluated_back_to_back(dataset):
    from backend.runner import run_tasks
    specs = [json.loads(t["spec_json"]) for t in run_tasks(dict(dataset_id=dataset, task_limit=None))]
    pos = {}
    for i, s in enumerate(specs):
        if s.get("counterfactual_pair_id"):
            pos.setdefault(s["counterfactual_pair_id"], []).append((i, s["counterfactual_role"]))
    full = [sorted(v) for v in pos.values() if len(v) == 2]
    assert full, "fixture dataset should contain at least one complete twin pair"
    assert all(b[0] == a[0] + 1 and (a[1], b[1]) == ("A", "B") for a, b in full)


def _length_capped(req):
    """An OpenAI-style reasoning model that needs more than 2048 output tokens before it answers."""
    if req["body"]["max_tokens"] <= 2048:
        return 200, openai_reply("", finish="length", tokens=2100)
    return None


def test_truncated_answer_is_retried_once_with_larger_budget(api):
    api.script = _length_capped
    r = VLMClient().complete("acme/e2e:free", "think hard", image_bytes=b"img-trunc")
    sent = [p["body"]["max_tokens"] for p in api.posts()]
    assert sent == [config.VLM_MAX_TOKENS, config.VLM_MAX_TOKENS_RETRY] and r["text"] == ANSWER and r["blocked"] is None
    api.reset()
    api.script = lambda req: (200, openai_reply("", finish="length"))        # still cut off at the larger budget
    r = VLMClient().complete("acme/e2e:free", "think forever", image_bytes=b"img-trunc")
    assert len(api.posts()) == 2 and "retried with max_tokens=" in r["blocked"]
    VLMClient().complete("acme/e2e:free", "think forever", image_bytes=b"img-trunc")
    assert len(api.posts()) == 2                                                 # final verdict is cached, not retried again


def test_gemini_max_tokens_is_retried_once(api):
    def capped(req):
        if req["body"]["generationConfig"]["maxOutputTokens"] <= 2048:
            return 200, {"candidates": [{"content": {"role": "model", "parts": []}, "finishReason": "MAX_TOKENS"}],
                         "usageMetadata": {"totalTokenCount": 2060}}
        return None
    api.script = capped
    r = VLMClient().complete("gemini-2.5-flash", "long think", image_bytes=b"img-gem-trunc")
    sent = [p["body"]["generationConfig"]["maxOutputTokens"] for p in api.posts()]
    assert sent == [config.VLM_MAX_TOKENS, config.VLM_MAX_TOKENS_RETRY] and r["text"] == ANSWER and r["blocked"] is None


def test_resume_reevaluates_answers_truncated_by_old_budget(api, dataset, monkeypatch):
    monkeypatch.setattr(config, "VLM_MAX_TOKENS_RETRY", config.VLM_MAX_TOKENS)  # old behaviour: no retry
    api.script = _length_capped
    rid = create_run(dataset, "acme/e2e-trunc:free", False, limit=2)
    execute_run(rid)
    rows = q("SELECT * FROM eval_results WHERE run_id=?", (rid,))
    assert all(r["failure_category"] == "FORMAT_ERROR" and "finish_reason=length" in r["blocked_reason"] for r in rows)
    monkeypatch.setattr(config, "VLM_MAX_TOKENS_RETRY", 8192)
    execute_run(rid)
    rows = q("SELECT * FROM eval_results WHERE run_id=?", (rid,))
    assert len(rows) == 2 and all(r["blocked_reason"] is None for r in rows)


def test_eta_and_interrupted_runs(api, dataset):
    from backend.routers import evaluations as E
    rid = create_run(dataset, "acme/e2e:free", False, limit=4)
    ex("UPDATE eval_runs SET status='running', n_done=2, n_total=4, session_start_done=0, started_at=?, updated_at=? WHERE id=?",
       ("2026-01-01T00:00:00+00:00", "2026-01-01T00:00:10+00:00", rid))
    assert E.get_eval(rid)["eta_s"] == 10
    init_db()   # server restart
    r = E.get_eval(rid)
    assert r["status"] == "paused" and "Resume" in r["error"]


def test_benchmark_db_imported_only_if_present(tmp_path, monkeypatch):
    import backend.database as D
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "a.db")
    monkeypatch.setattr(config, "BENCHMARK_DB", tmp_path / "missing.db")
    assert D.init_db() is False and q("SELECT * FROM eval_runs") == []
    bench = tmp_path / "bench.db"
    c = sqlite3.connect(bench)   # eval_runs as created by the first schema version (before progress columns existed)
    c.execute("""CREATE TABLE eval_runs (id TEXT PRIMARY KEY, dataset_id TEXT, model_name TEXT, provider TEXT, temperature REAL,
                 enable_diagnostics INTEGER, status TEXT, progress_pct REAL DEFAULT 0, summary_metrics_json TEXT, error TEXT,
                 created_at TEXT, finished_at TEXT)""")
    c.execute("INSERT INTO eval_runs (id, model_name, status) VALUES ('run_real','acme/x','completed')"); c.commit(); c.close()
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "b.db")
    monkeypatch.setattr(config, "BENCHMARK_DB", bench)
    assert D.init_db() is True
    cols = {r["name"] for r in q("PRAGMA table_info(eval_runs)")}
    assert {"n_total", "errors_json", "task_limit"} <= cols                  # old DB migrated in place
    assert q1("SELECT id FROM eval_runs")["id"] == "run_real"
