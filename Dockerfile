# ---- 1. build the React UI (esbuild) ----
FROM node:20-alpine AS web
WORKDIR /web
COPY frontend/package.json ./
RUN npm install --no-audit --no-fund
COPY frontend/ ./
RUN rm -rf node_modules/.cache && npm run build

# ---- 2. API + engine + Chromium ----
# pinned by digest (Python 3.12.16, Debian 13.7): same image -> byte-identical PNGs on every rebuild
FROM python:3.12.16-slim@sha256:fcefb7d5f34a7307958990342fcbcc7a931dae8ce7cc219d3fb5837aeddfc79a
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PLAYWRIGHT_BROWSERS_PATH=/ms-playwright MPLBACKEND=Agg
WORKDIR /app
COPY requirements.txt .
# libatomic1: Playwright's bundled Node driver needs it before it can install Chromium's own deps
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 \
 && pip install --no-cache-dir -r requirements.txt \
 && python -m playwright install --with-deps chromium \
 && rm -rf /var/lib/apt/lists/*
COPY engine/ engine/
COPY backend/ backend/
COPY scripts/ scripts/
COPY tests/ tests/
COPY artifacts/ artifacts/
COPY pytest.ini ./
COPY --from=web /web/dist frontend/dist
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=20s CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/api/health')"
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000"]
