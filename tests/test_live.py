"""Real API calls (python -m pytest -m live). Each provider's tests are skipped when its key is missing.

One real main call on a real 1024x768 task image, a cache hit for the identical request, and the 2-stage probe.
A provider that reports its daily quota as exhausted (QuotaExhausted) is skipped with that reason, not failed:
the code path is covered offline by test_backend, and an empty free-tier allowance says nothing about correctness.
Costs ~3 requests per provider on a fresh test DB (OpenRouter free keys allow ~50/day).
"""
import functools, json, os
import pytest
from backend import config
from backend.database import init_db
from backend.diagnostics import attribute_failure, run_probe
from backend.grader import extract_answer
from backend.runner import build_prompt, image_bytes
from backend.vlm_client import QuotaExhausted, VLMClient, check_provider
from engine.factory import generate_dataset

pytestmark = pytest.mark.live
config.VLM_FALLBACK = False      # each live test must prove its own provider works, never a fallback
init_db()

LIVE = {
    "openrouter": (config.OPENROUTER_API_KEY, os.getenv("LIVE_OPENROUTER_MODEL") or "nvidia/nemotron-3.5-super-vl:free"),
    "gemini": (config.GEMINI_API_KEY, os.getenv("LIVE_GEMINI_MODEL") or (config.GEMINI_MODELS[0] if config.GEMINI_MODELS else "gemini-3.5-flash-lite")),
    "nvidia": (config.NVIDIA_API_KEY, os.getenv("LIVE_NVIDIA_MODEL") or "nvidia:" + (config.NVIDIA_MODELS or ["nvidia/nemotron-3.5-super-vl-120b-a12b"])[0]),
    "groq": (config.GROQ_API_KEY, os.getenv("LIVE_GROQ_MODEL") or "groq:" + (config.GROQ_MODELS or ["qwen/qwen3.8-27b"])[0]),
}


@pytest.fixture(scope="module")
def chart_task():
    ds = "live_probe"
    res = generate_dataset(ds, str(config.DATASETS_DIR / ds), seed=11, n_per=1, include_cf=False, include_unans=False)
    spec = next(s for s in res["accepted"] if s["domain"] == "chart")
    return spec


def _skip_without(provider):
    key, model = LIVE[provider]
    if not key:
        pytest.skip(f"{provider}: no API key in the environment")
    return model


def quota_skips(fn):
    @functools.wraps(fn)
    def wrapper(*a, **k):
        try:
            return fn(*a, **k)
        except QuotaExhausted as e:
            pytest.skip(f"provider daily quota exhausted - rerun after it resets: {str(e)[:120]}")
    return wrapper


@pytest.mark.parametrize("provider", list(LIVE))
@quota_skips
def test_live_main_call_parse_and_cache(provider, chart_task):
    model = _skip_without(provider)
    from PIL import Image
    import io
    img = image_bytes(chart_task)
    assert Image.open(io.BytesIO(img)).size == (1024, 768)
    c = VLMClient(mode="live")
    r = c.complete(model, build_prompt(chart_task), image_bytes=img, image_sha=chart_task["image_sha256"], kind="main")
    assert not r["cached"] and r["latency_ms"] > 0 and r["tokens"] > 0, r
    assert json.loads(r["api_json"]), "raw provider JSON must be stored"
    assert r["blocked"] is None, r["blocked"]
    assert extract_answer(r["text"]) is not None, f"unparseable reply: {r['text'][:300]}"
    again = c.complete(model, build_prompt(chart_task), image_bytes=img, image_sha=chart_task["image_sha256"], kind="main")
    assert again["cached"] and again["text"] == r["text"]


@pytest.mark.parametrize("provider", list(LIVE))
@quota_skips
def test_live_two_stage_probe(provider, chart_task):
    model = _skip_without(provider)
    p = run_probe(VLMClient(mode="live"), model, chart_task, image_bytes(chart_task))
    assert p["stage1_response"] and p["stage2_response"]
    assert isinstance(p["stage1_correct"], bool) and isinstance(p["stage2_correct"], bool)
    assert attribute_failure(True, p["stage1_correct"], p["stage2_correct"]) in ("PERCEPTION_ERROR", "REASONING_ERROR", "COMPOUND_ERROR")


@pytest.mark.parametrize("provider", list(LIVE))
@quota_skips
def test_live_provider_connection_check(provider):
    model = _skip_without(provider)
    res = check_provider(provider, model)
    if res.get("kind") == "QuotaExhausted":
        raise QuotaExhausted(res["error"])
    assert res["ok"], res
