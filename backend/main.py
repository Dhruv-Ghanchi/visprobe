"""VisProbe API server.  uvicorn backend.main:app --port 8000

Handlers live in backend/routers as plain functions; this module adapts them to FastAPI
(falls back to bare Starlette - FastAPI's own foundation - if FastAPI is not installed).
"""
from __future__ import annotations
import inspect, json, threading
from . import config
from .database import init_db
from .routers import ROUTES, FileResult, HTTPError
from .routers import datasets, evaluations, audits  # noqa: F401  (registers routes)
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.staticfiles import StaticFiles

try:
    from fastapi import FastAPI
    from fastapi.middleware.cors import CORSMiddleware
    app = FastAPI(title="VisProbe", version="1.0.0", description="Deterministic visual task factory & VLM diagnostic harness")
    _add = lambda path, ep, m: app.add_api_route(path, ep, methods=[m])
except ImportError:  # pragma: no cover
    from starlette.applications import Starlette
    from starlette.middleware.cors import CORSMiddleware
    app = Starlette()
    _add = lambda path, ep, m: app.add_route(path, ep, methods=[m])

app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


def _cast(v, ann):
    if ann in (int, "int"): return int(v)
    if ann in (bool, "bool"): return str(v).lower() in ("1", "true", "yes")
    return v


def _endpoint(fn):
    sig = inspect.signature(fn)

    async def ep(request: Request):
        kw = {}
        for name, p in sig.parameters.items():
            if name == "body":
                try:
                    kw["body"] = await request.json()
                except Exception:
                    kw["body"] = {}
            elif name in request.path_params:
                kw[name] = request.path_params[name]
            elif name in request.query_params:
                kw[name] = _cast(request.query_params[name], p.annotation)
        try:
            import anyio
            out = await anyio.to_thread.run_sync(lambda: fn(**kw))
        except HTTPError as e:
            return JSONResponse({"detail": e.detail}, status_code=e.status)
        except TypeError as e:
            return JSONResponse({"detail": f"bad request: {e}"}, status_code=422)
        if isinstance(out, FileResult):
            return Response(out.content, media_type=out.media_type,
                            headers={"Content-Disposition": f'attachment; filename="{out.filename}"'})
        return JSONResponse(json.loads(json.dumps(out, default=str)))
    ep.__name__ = fn.__name__
    return ep


for method, path, fn in ROUTES:
    _add(path, _endpoint(fn), method)

init_db()
if config.OPENROUTER_API_KEY and config.OPENROUTER_DISCOVERY:
    # list OpenRouter's free vision models in the UI; runs in the background so startup never blocks on the network
    from .vlm_client import discover_openrouter_models
    threading.Thread(target=discover_openrouter_models, daemon=True, name="openrouter-discovery").start()
config.DATASETS_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/artifacts", StaticFiles(directory=str(config.ARTIFACTS)), name="artifacts")
if config.FRONTEND_DIST.exists():
    app.mount("/", StaticFiles(directory=str(config.FRONTEND_DIST), html=True), name="ui")
