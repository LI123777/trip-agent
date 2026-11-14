# Conda 环境 trip-agent（Windows 下若没有 make，直接执行对应命令即可）
PY ?= python

.PHONY: env env-recreate data rag eval-quick eval-all test demo api frontend-install frontend-build docker-up docker-down data-all start start-local start-docker stop

env:
	powershell -ExecutionPolicy Bypass -File scripts/setup_conda_env.ps1

env-recreate:
	powershell -ExecutionPolicy Bypass -File scripts/setup_conda_env.ps1 -ForceRecreate

data-all:
	$(PY) backend/scripts/build_all_cities.py

data:
	$(PY) backend/scripts/fetch_pois.py
	$(PY) backend/scripts/fetch_extra_pois.py
	$(PY) backend/scripts/label_poi_metadata.py
	$(PY) backend/scripts/build_travel_matrix.py

rag:
	$(PY) backend/scripts/ingest_guides.py

eval-quick:
	$(PY) backend/app/cli.py eval --split dev --limit 12

eval-all:
	$(PY) backend/app/cli.py eval --split all

test:
	$(PY) -m pytest backend/tests -q

demo:
	$(PY) backend/scripts/demo.py --config g3

api:
	$(PY) -m uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 8000 --reload

frontend-install:
	cd frontend && npm install

frontend-build:
	cd frontend && npm run build

docker-up:
	docker compose up --build -d

docker-down:
	docker compose down

start:
	powershell -ExecutionPolicy Bypass -File start.ps1

start-local:
	powershell -ExecutionPolicy Bypass -File start.ps1 -Mode local

start-docker:
	powershell -ExecutionPolicy Bypass -File start.ps1 -Mode docker

stop:
	powershell -ExecutionPolicy Bypass -File stop.ps1


