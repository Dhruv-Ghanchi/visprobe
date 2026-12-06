import os
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass


def _list(name: str, default: str = "") -> list:
    return [m.strip() for m in os.getenv(name, default).split(",") if m.strip()]


ROOT = Path(__file__).resolve().parent.parent
ARTIFACTS = Path(os.getenv("VISPROBE_ARTIFACTS", ROOT / "artifacts"))
DATASETS_DIR = ARTIFACTS / "datasets"
DATA_DIR = Path(os.getenv("VISPROBE_DATA", ROOT / "data"))
DB_PATH = Path(os.getenv("VISPROBE_DB", DATA_DIR / "visprobe.db"))
# Real benchmark bundle (produced by scripts/run_benchmark.py). Imported on first start only if the file exists.
BENCHMARK_DB = Path(os.getenv("VISPROBE_BENCHMARK_DB", ARTIFACTS / "benchmark" / "visprobe_benchmark.db"))
FRONTEND_DIST = ROOT / "frontend" / "dist"

# --- providers ---------------------------------------------------------------------------------------------
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_BASE_URL = os.getenv("GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
# gemini-2.5-* is closed to new API users; 3.5 flash-lite answers chart tasks in ~3 s on the free tier
GEMINI_MODELS = _list("GEMINI_MODELS", "gemini-3.5-flash-lite,gemini-3.1-flash-lite")

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "").strip()
OPENROUTER_BASE_URL = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1").rstrip("/")
# Extra OpenRouter models to always list (in addition to the free vision models discovered at startup).
OPENROUTER_MODELS = _list("OPENROUTER_MODELS")
OPENROUTER_DISCOVERY = os.getenv("OPENROUTER_DISCOVERY", "1") not in ("0", "false", "no", "")

# Optional OpenAI-compatible endpoint (local vLLM / Ollama / LM Studio ...), e.g. http://localhost:11434/v1
CUSTOM_VLM_BASE_URL = os.getenv("CUSTOM_VLM_BASE_URL", "").strip().rstrip("/")
CUSTOM_VLM_API_KEY = os.getenv("CUSTOM_VLM_API_KEY", "").strip()
CUSTOM_VLM_MODELS = _list("CUSTOM_VLM_MODELS")

# NVIDIA API catalog (build.nvidia.com, OpenAI-compatible). Models appear as nvidia:<id>.
NVIDIA_API_KEY = os.getenv("NVIDIA_API_KEY", "").strip()
NVIDIA_BASE_URL = os.getenv("NVIDIA_BASE_URL", "https://integrate.api.nvidia.com/v1").rstrip("/")
NVIDIA_MODELS = _list("NVIDIA_MODELS", "nvidia/nemotron-3.5-super-vl-120b-a12b,nvidia/nemotron-3-nano-omni-30b-a3b-reasoning")

# Groq (OpenAI-compatible). Models appear as groq:<id>.
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
GROQ_BASE_URL = os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/")
GROQ_MODELS = _list("GROQ_MODELS", "qwen/qwen3.8-27b")

# Same-model fallback: when the primary provider is out of quota (or keeps failing), the call goes to another provider
# serving the SAME weights. Each fallback answer is tagged in its stored API JSON ("x_visprobe_route").
# Format: primary=>fallback1|fallback2 ; entries separated by ";". VLM_FALLBACK=0 disables it.
VLM_FALLBACK = os.getenv("VLM_FALLBACK", "1") not in ("0", "false", "no", "")
VLM_FALLBACKS = os.getenv("VLM_FALLBACKS",
                          "nvidia/nemotron-3.5-super-vl:free=>nvidia:nvidia/nemotron-3.5-super-vl-120b-a12b;"
                          "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free=>nvidia:nvidia/nemotron-3-nano-omni-30b-a3b-reasoning")
# after a daily-quota error, skip the exhausted provider (go straight to the fallback) for this long
VLM_QUOTA_COOLDOWN_S = float(os.getenv("VLM_QUOTA_COOLDOWN_S", "3600"))


def fallbacks() -> dict:
    out = {}
    for entry in VLM_FALLBACKS.split(";"):
        if "=>" in entry:
            src, dst = entry.split("=>", 1)
            out[src.strip()] = [d.strip() for d in dst.split("|") if d.strip()]
    return out

# --- client behaviour --------------------------------------------------------------------------------------
VLM_MODE = os.getenv("VLM_MODE", "live").lower()          # live | replay (cache-only, zero API calls)
VLM_PACING_S = float(os.getenv("VLM_PACING_S", "1.5"))
VLM_TIMEOUT_S = float(os.getenv("VLM_TIMEOUT_S", "60"))
VLM_MAX_TOKENS = int(os.getenv("VLM_MAX_TOKENS", "2048"))  # reasoning models spend tokens before the answer
VLM_MAX_TOKENS_RETRY = int(os.getenv("VLM_MAX_TOKENS_RETRY", "8192"))  # one retry when the answer was cut off by the budget
