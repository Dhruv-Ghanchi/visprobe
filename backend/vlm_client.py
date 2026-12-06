"""Unified VLM client for real providers only: Gemini (AI Studio REST), OpenRouter, NVIDIA, Groq and any
OpenAI-compatible endpoint. Same-model fallback across providers: see config.VLM_FALLBACKS.

Quota protection and failure handling:
  * every response is cached in SQLite keyed by sha256(image_hash | prompt_hash | model_id) -> re-runs cost 0 API calls
  * per-provider pacing (VLM_PACING_S, default 1.5 s)
  * HTTP 429/5xx -> backoff 1 s / 2 s / 4 s (honours Retry-After), then TransientError (the runner skips that task)
  * daily quota exhausted -> QuotaExhausted immediately (the runner pauses the run with status 'paused_quota')
  * safety blocks / empty candidates -> a reply with `blocked` set to the provider's raw reason (graded FORMAT_ERROR)
  * VLM_MODE=replay -> cache-only (raises CacheMiss instead of calling the network)
Stdlib urllib only.
"""
from __future__ import annotations
import base64, hashlib, json, re, socket, threading, time, urllib.error, urllib.request
from typing import Optional
from . import config
from .database import now, q1, ex

SYSTEM_PROMPT = ("Analyze the image carefully and answer the user's question.\n"
                 "If the image does not contain enough information to answer the question with certainty, output UNANSWERABLE.\n"
                 "Provide your reasoning briefly, then output your final answer inside <answer>...</answer> tags.")
PROBE_SYSTEM = "Follow the instructions exactly. Output only what is requested."
API_JSON_MAX = 20000          # chars of provider JSON kept per call (no image data is ever echoed back)
RETRY_STATUS = (429, 500, 502, 503, 504)
_DAILY = re.compile(r"per[-_ ]?day|daily|PerDay", re.I)


class CacheMiss(RuntimeError):
    pass


class VLMError(RuntimeError):
    """Non-retryable provider error (bad request, auth, unknown model ...)."""


class TransientError(VLMError):
    """Retryable error that persisted after all backoff attempts (rate limit, 5xx, timeout)."""


class QuotaExhausted(VLMError):
    """Daily quota (or credit) exhausted - retrying today is pointless; the run is paused."""


# ---------------------------------------------------------------------------------------------- model catalog
_DISCOVERED = {"models": [], "fetched_at": None, "error": None}
_DISC_LOCK = threading.Lock()


def is_free_vision(m: dict) -> bool:
    """OpenRouter /models entry -> True for free models that accept images and answer in text."""
    mid = m.get("id", "")
    if not mid or mid.startswith("openrouter/"):          # meta-routers pick a random model: not reproducible
        return False
    arch = m.get("architecture") or {}
    ins = arch.get("input_modalities") or []
    outs = arch.get("output_modalities") or ["text"]
    if "image" not in ins or set(outs) != {"text"}:
        return False
    pr = m.get("pricing") or {}
    try:
        zero = all(float(pr.get(k) or 0) == 0 for k in ("prompt", "completion", "request", "image"))
    except (TypeError, ValueError):
        zero = False
    return mid.endswith(":free") or (bool(pr) and zero)


def discover_openrouter_models(timeout: float = 20) -> list:
    """GET {OPENROUTER_BASE_URL}/models (public endpoint, costs no quota) and keep free vision models."""
    try:
        with urllib.request.urlopen(urllib.request.Request(f"{config.OPENROUTER_BASE_URL}/models",
                                                           headers={"Accept": "application/json"}), timeout=timeout) as r:
            data = json.loads(r.read().decode()).get("data", [])
        found = sorted((dict(id=m["id"], name=m.get("name") or m["id"], context_length=m.get("context_length"))
                        for m in data if is_free_vision(m)), key=lambda x: x["id"])
        with _DISC_LOCK:
            _DISCOVERED.update(models=found, fetched_at=now(), error=None)
    except Exception as e:  # network down etc. - the configured OPENROUTER_MODELS still work
        with _DISC_LOCK:
            _DISCOVERED.update(error=f"{type(e).__name__}: {e}"[:300], fetched_at=now())
    return list(_DISCOVERED["models"])


def discovery_state() -> dict:
    with _DISC_LOCK:
        return dict(count=len(_DISCOVERED["models"]), fetched_at=_DISCOVERED["fetched_at"], error=_DISCOVERED["error"])


def providers() -> dict:
    return {
        "gemini": dict(configured=bool(config.GEMINI_API_KEY), key_env="GEMINI_API_KEY",
                       get_key_url="https://aistudio.google.com/apikey", models=list(config.GEMINI_MODELS)),
        "openrouter": dict(configured=bool(config.OPENROUTER_API_KEY), key_env="OPENROUTER_API_KEY",
                           get_key_url="https://openrouter.ai/keys", discovery=discovery_state(),
                           models=[m["id"] for m in _openrouter_models()]),
        "nvidia": dict(configured=bool(config.NVIDIA_API_KEY), key_env="NVIDIA_API_KEY",
                       get_key_url="https://build.nvidia.com", models=["nvidia:" + m for m in config.NVIDIA_MODELS]),
        "groq": dict(configured=bool(config.GROQ_API_KEY), key_env="GROQ_API_KEY",
                     get_key_url="https://console.groq.com/keys", models=["groq:" + m for m in config.GROQ_MODELS]),
        "custom": dict(configured=bool(config.CUSTOM_VLM_BASE_URL and config.CUSTOM_VLM_MODELS), key_env="CUSTOM_VLM_BASE_URL",
                       base_url=config.CUSTOM_VLM_BASE_URL or None, models=["custom:" + m for m in config.CUSTOM_VLM_MODELS]),
    }


PREFIXED = ("nvidia", "groq", "custom")          # providers whose model ids are written <provider>:<id>
KEY_ENV = {"gemini": "GEMINI_API_KEY", "openrouter": "OPENROUTER_API_KEY", "nvidia": "NVIDIA_API_KEY",
           "groq": "GROQ_API_KEY", "custom": "CUSTOM_VLM_BASE_URL"}


def _openai_endpoint(prov: str):
    """-> (base_url, api_key, extra_headers) for an OpenAI-compatible provider."""
    return {
        "openrouter": (config.OPENROUTER_BASE_URL, config.OPENROUTER_API_KEY, {"X-Title": "VisProbe"}),
        "nvidia": (config.NVIDIA_BASE_URL, config.NVIDIA_API_KEY, {}),
        "groq": (config.GROQ_BASE_URL, config.GROQ_API_KEY, {}),
        "custom": (config.CUSTOM_VLM_BASE_URL, config.CUSTOM_VLM_API_KEY, {}),
    }[prov]


def any_provider_configured() -> bool:
    return any(p["configured"] for p in providers().values())


def _openrouter_models() -> list:
    with _DISC_LOCK:
        disc = list(_DISCOVERED["models"])
    seen = {m["id"] for m in disc}
    return [dict(m, source="discovered") for m in disc] + \
        [dict(id=m, name=m, context_length=None, source="configured") for m in config.OPENROUTER_MODELS if m not in seen]


def model_catalog() -> list:
    out = [dict(id=m, provider="gemini", available=bool(config.GEMINI_API_KEY), label=m, source="configured")
           for m in config.GEMINI_MODELS]
    out += [dict(id=m["id"], provider="openrouter", available=bool(config.OPENROUTER_API_KEY), label=m["name"], source=m["source"])
            for m in _openrouter_models()]
    out += [dict(id="nvidia:" + m, provider="nvidia", available=bool(config.NVIDIA_API_KEY), label=f"{m} (NVIDIA)", source="configured")
            for m in config.NVIDIA_MODELS]
    out += [dict(id="groq:" + m, provider="groq", available=bool(config.GROQ_API_KEY), label=f"{m} (Groq)", source="configured")
            for m in config.GROQ_MODELS]
    if config.CUSTOM_VLM_BASE_URL:
        out += [dict(id="custom:" + m, provider="custom", available=True, label=f"{m} (custom endpoint)", source="configured")
                for m in config.CUSTOM_VLM_MODELS]
    fb = config.fallbacks() if config.VLM_FALLBACK else {}
    for m in out:
        m["fallbacks"] = fb.get(m["id"], [])
    return out


def provider_of(model: str) -> str:
    pre = model.split(":", 1)[0]
    if ":" in model and pre in PREFIXED:
        return pre
    if model in config.GEMINI_MODELS or model.startswith("gemini"):
        return "gemini"
    if "/" in model:
        return "openrouter"
    raise VLMError(f"cannot tell which provider serves model '{model}'")


def _h(s) -> str:
    return hashlib.sha256(s.encode() if isinstance(s, str) else s).hexdigest()


# ---------------------------------------------------------------------------------------------- transport
class _Pacer:
    def __init__(self):
        self.lock = threading.Lock()
        self.last = {}

    def wait(self, provider):
        with self.lock:
            dtime = time.monotonic() - self.last.get(provider, 0)
            if dtime < config.VLM_PACING_S:
                time.sleep(config.VLM_PACING_S - dtime)
            self.last[provider] = time.monotonic()


PACER = _Pacer()


def _retry_after(headers) -> Optional[float]:
    ra = headers.get("Retry-After") if headers else None
    try:
        return min(max(float(ra), 0.0), 60.0) if ra is not None else None
    except ValueError:
        return None


def _classify(code: int, msg: str, headers) -> Optional[VLMError]:
    """Return the exception for a non-2xx answer, or None if it should be retried."""
    if code == 402 or (code == 429 and _DAILY.search(msg or "")):
        reset = headers.get("X-RateLimit-Reset") if headers else None
        return QuotaExhausted(f"HTTP {code} quota exhausted: {msg[:300]}" + (f" (reset {reset})" if reset else ""))
    if code in RETRY_STATUS:
        return None
    return VLMError(f"HTTP {code}: {msg[:300]}")


def _post(url, body, headers, provider, sleep=time.sleep) -> dict:
    data = json.dumps(body).encode()
    delays = [1, 2, 4]
    last = ""
    for attempt in range(len(delays) + 1):
        PACER.wait(provider)
        # an explicit User-Agent: Cloudflare-fronted APIs (Groq) reject urllib's default with 403 / error 1010
        req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json", "User-Agent": "VisProbe/1.0",
                                                              **headers}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=config.VLM_TIMEOUT_S) as r:
                out = json.loads(r.read().decode() or "{}")
            err = out.get("error") if isinstance(out, dict) and not (out.get("choices") or out.get("candidates")) else None
            if not err:
                return out
            # OpenAI-compatible gateways sometimes return HTTP 200 with an error object
            code = int(err.get("code") or 500) if str(err.get("code", "")).isdigit() else 500
            msg = json.dumps(err)[:600]
            exc, hdrs = _classify(code, msg, None), None
        except urllib.error.HTTPError as e:
            msg = e.read()[:600].decode(errors="ignore")
            code, hdrs = e.code, e.headers
            exc = _classify(code, msg, hdrs)
        except (urllib.error.URLError, TimeoutError, socket.timeout, ConnectionError) as e:
            code, msg, hdrs, exc = 0, f"network error: {e}", None, None
        if exc is not None:
            raise exc
        last = f"HTTP {code}: {msg[:300]}" if code else msg
        if attempt < len(delays):
            wait = _retry_after(hdrs)
            sleep(wait if wait is not None else delays[attempt])
    raise TransientError(f"retries exhausted ({provider}): {last}")


# ---------------------------------------------------------------------------------------------- parsers
def parse_gemini(r: dict):
    """-> (text, tokens, blocked_reason|None)"""
    tokens = int((r.get("usageMetadata") or {}).get("totalTokenCount") or 0)
    pf = r.get("promptFeedback") or {}
    if pf.get("blockReason"):
        return "", tokens, f"prompt blocked: {pf['blockReason']}"
    cands = r.get("candidates") or []
    if not cands:
        return "", tokens, "no candidates returned"
    c = cands[0]
    parts = (c.get("content") or {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
    if not text.strip():
        return "", tokens, f"empty candidate (finishReason={c.get('finishReason', 'unknown')})"
    return text, tokens, None


def parse_openai(r: dict):
    """OpenAI-compatible chat completion -> (text, tokens, blocked_reason|None)"""
    tokens = int((r.get("usage") or {}).get("total_tokens") or 0)
    ch = r.get("choices") or []
    if not ch:
        return "", tokens, "no choices returned"
    msg = ch[0].get("message") or {}
    content = msg.get("content")
    if isinstance(content, list):
        content = "".join(p.get("text", "") for p in content if isinstance(p, dict))
    fr = ch[0].get("finish_reason") or ch[0].get("native_finish_reason")
    if fr == "content_filter" or msg.get("refusal"):
        return content or "", tokens, f"blocked (finish_reason={fr}, refusal={msg.get('refusal')!r})"
    if not (content or "").strip():
        return "", tokens, f"empty content (finish_reason={fr})"
    return content, tokens, None


# ---------------------------------------------------------------------------------------------- client
_QUOTA_HIT = {}     # provider -> monotonic time of its last daily-quota error


def _quota_cooling(prov: str) -> bool:
    t = _QUOTA_HIT.get(prov)
    return t is not None and time.monotonic() - t < config.VLM_QUOTA_COOLDOWN_S


def is_truncated(blocked) -> bool:
    """Empty answer because the output-token budget ran out, not yet retried with VLM_MAX_TOKENS_RETRY."""
    b = blocked or ""
    return ("finish_reason=length" in b or "MAX_TOKENS" in b) and "retried" not in b


class VLMClient:
    def __init__(self, mode: Optional[str] = None):
        self.mode = mode or config.VLM_MODE

    def complete(self, model: str, prompt: str, image_bytes: Optional[bytes] = None, image_sha: Optional[str] = None,
                 kind: str = "main", **_) -> dict:
        img_h = image_sha or (_h(image_bytes) if image_bytes else "none")
        key = _h(f"{img_h}|{_h(prompt)}|{model}")
        row = q1("SELECT response, latency_ms, tokens, api_json, blocked FROM vlm_cache WHERE key=?", (key,))
        if row and not (self.mode != "replay" and is_truncated(row["blocked"])):
            return dict(text=row["response"], latency_ms=row["latency_ms"], tokens=row["tokens"], cached=True,
                        api_json=row["api_json"], blocked=row["blocked"])
        if self.mode == "replay":
            raise CacheMiss(f"replay mode: no cached response for {model}")
        t0 = time.monotonic()
        text, tok, api, blocked = self.call(model, prompt, image_bytes, kind)
        if is_truncated(blocked) and config.VLM_MAX_TOKENS_RETRY > config.VLM_MAX_TOKENS:
            # reasoning models can spend the whole budget thinking: one retry with a larger budget
            text, tok2, api, blocked = self.call(model, prompt, image_bytes, kind, max_tokens=config.VLM_MAX_TOKENS_RETRY)
            tok += tok2
            if blocked:
                blocked = f"{blocked} - retried with max_tokens={config.VLM_MAX_TOKENS_RETRY}"
        lat = int((time.monotonic() - t0) * 1000)
        ex("INSERT OR REPLACE INTO vlm_cache (key,model_id,image_hash,prompt_hash,response,latency_ms,tokens,created_at,api_json,blocked) "
           "VALUES (?,?,?,?,?,?,?,?,?,?)", (key, model, img_h, _h(prompt), text, lat, tok, now(), api, blocked))
        return dict(text=text, latency_ms=lat, tokens=tok, cached=False, api_json=api, blocked=blocked)

    def call(self, model, prompt, img=None, kind="main", max_tokens=None, fallback=True):
        """One uncached provider call -> (text, tokens, api_json, blocked_reason).
        If the provider is out of quota (or still failing after retries) and VLM_FALLBACKS names another provider serving
        the same weights, the call goes there instead; the stored JSON then carries x_visprobe_route."""
        chain = [model] + (config.fallbacks().get(model, []) if fallback and config.VLM_FALLBACK else [])
        reasons = []
        for i, m in enumerate(chain):
            prov = provider_of(m)
            last = i == len(chain) - 1
            if not last and _quota_cooling(prov):
                reasons.append(f"{prov}: daily quota exhausted earlier (cooling down)")
                continue
            try:
                r, text, tok, blocked = self._call_one(m, prompt, img, kind, max_tokens)
            except QuotaExhausted as e:
                _QUOTA_HIT[prov] = time.monotonic()
                if last:
                    raise
                reasons.append(f"{prov}: {str(e)[:200]}")
                continue
            except TransientError as e:
                if last:
                    raise
                reasons.append(f"{prov}: {str(e)[:200]}")
                continue
            if m != model:
                r = {"x_visprobe_route": {"requested": model, "served_by": m, "provider": prov, "why": reasons}, **r}
            return text, tok, json.dumps(r)[:API_JSON_MAX], blocked
        raise VLMError(f"no provider could serve {model}: {reasons}")    # only reachable if every link was cooling

    def _call_one(self, model, prompt, img, kind, max_tokens):
        prov = provider_of(model)
        system = SYSTEM_PROMPT if kind == "main" else PROBE_SYSTEM
        max_tokens = max_tokens or config.VLM_MAX_TOKENS
        if prov == "gemini":
            r = self._gemini(model, prompt, img, system, max_tokens)
            return (r, *parse_gemini(r))
        r = self._openai_compat(prov, model, prompt, img, system, max_tokens)
        return (r, *parse_openai(r))

    def _gemini(self, model, prompt, img, system, max_tokens):
        if not config.GEMINI_API_KEY:
            raise VLMError("GEMINI_API_KEY not set")
        parts = ([{"inline_data": {"mime_type": "image/png", "data": base64.b64encode(img).decode()}}] if img else []) + [{"text": prompt}]
        gen = {"temperature": 0, "maxOutputTokens": max_tokens}
        if "2.5" in model:                         # 2.5 models think by default; keep answers within the token budget
            gen["thinkingConfig"] = {"thinkingBudget": 0 if "flash" in model else 128}
        body = {"systemInstruction": {"parts": [{"text": system}]}, "contents": [{"role": "user", "parts": parts}],
                "generationConfig": gen}
        return _post(f"{config.GEMINI_BASE_URL}/models/{model}:generateContent", body, {"x-goog-api-key": config.GEMINI_API_KEY}, "gemini")

    def _openai_compat(self, prov, model, prompt, img, system, max_tokens):
        base, key, headers = _openai_endpoint(prov)
        if not (base if prov == "custom" else key):
            raise VLMError(f"{KEY_ENV[prov]} not set")
        name = model.split(":", 1)[1] if prov in PREFIXED else model
        headers = ({"Authorization": f"Bearer {key}"} if key else {}) | headers
        content = [{"type": "text", "text": prompt}]
        if img:
            content.append({"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(img).decode()}})
        body = {"model": name, "temperature": 0, "max_tokens": max_tokens,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": content}]}
        return _post(f"{base}/chat/completions", body, headers, prov)


def check_provider(provider: str, model: Optional[str] = None) -> dict:
    """One tiny, uncached, real call (GET /api/providers/test). Uses `model`, else the first explicitly configured model
    (OPENROUTER_MODELS before discovered ones, which may be temporarily rate-limited upstream)."""
    p = providers().get(provider)
    if p is None:
        return dict(provider=provider, ok=False, error="unknown provider")
    if not p["configured"]:
        return dict(provider=provider, ok=False, error=f"not configured: set {p['key_env']} in .env and restart")
    if not model:
        preferred = list(config.OPENROUTER_MODELS) if provider == "openrouter" else []
        candidates = preferred + p["models"]
        if not candidates:
            return dict(provider=provider, ok=False, error="no models configured or discovered")
        model = candidates[0]
    t0 = time.monotonic()
    try:
        text, tok, _, blocked = VLMClient("live").call(model, "Reply with exactly: OK", None, "probe", max_tokens=512, fallback=False)
    except VLMError as e:
        return dict(provider=provider, model=model, ok=False, error=str(e)[:400], kind=type(e).__name__)
    return dict(provider=provider, model=model, ok=blocked is None, reply=text[:200], blocked=blocked, tokens=tok,
                latency_ms=int((time.monotonic() - t0) * 1000))
