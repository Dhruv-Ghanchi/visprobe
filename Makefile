.PHONY: setup ui run test test-live benchmark generate docker docker-test docker-test-live clean
setup:            ## local install (Python 3.10+, Node 18+)
	pip install -r requirements.txt && python -m playwright install chromium
	cd frontend && npm install && npm run build
ui:
	cd frontend && npm run build
run:              ## http://localhost:8000
	uvicorn backend.main:app --host 0.0.0.0 --port 8000
test:             ## offline suite (local stub API server, no keys needed)
	python -m pytest
test-live:        ## real API calls; tests for a provider without a key are skipped
	python -m pytest -m live
benchmark:        ## reproduce artifacts/benchmark/visprobe_benchmark.db with real models (resumable across days)
	python scripts/run_benchmark.py
generate:         ## CLI generation: make generate SEED=42 N=5
	python -m engine.factory --seed $(or $(SEED),42) --n $(or $(N),5) --out artifacts/datasets/cli_$(or $(SEED),42)
docker:
	docker compose up --build
docker-test:      ## run the full pytest suite inside the container image
	docker compose run --rm --no-deps -e VISPROBE_DB=/tmp/t.db visprobe python -m pytest
docker-test-live:
	docker compose run --rm --no-deps -e VISPROBE_DB=/tmp/t.db visprobe python -m pytest -m live
clean:
	rm -rf data frontend/dist .pytest_cache
