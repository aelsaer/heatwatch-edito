PYTHON ?= python
PIP ?= pip
UVICORN ?= uvicorn
PYTEST ?= pytest
RUFF ?= ruff
MYPY ?= mypy
HELM ?= helm

setup:
	$(PIP) install -e .[dev]

lint:
	$(RUFF) check src tests
	$(MYPY) src

test:
	PYTHONPATH=src $(PYTEST) -q

run-process-local:
	PYTHONPATH=src HEATWATCH_PIPELINE_CONFIG=config/pipeline.demo.yaml $(PYTHON) -m heatwatch.cli process run

run-service-local:
	PYTHONPATH=src HEATWATCH_OUTPUT_DIR=demo_output HEATWATCH_HOST=127.0.0.1 HEATWATCH_PORT=8000 $(PYTHON) -m heatwatch.cli serve

package-stac:
	PYTHONPATH=src HEATWATCH_OUTPUT_DIR=demo_output HEATWATCH_BASE_HREF=https://example.org/heatwatch/demo_output HEATWATCH_COLLECTION_ID=demo-marine-heat-stress-watch $(PYTHON) -m heatwatch.cli package-stac --out-dir demo_output/stac

format:
	$(RUFF) check --fix src tests

docker-build-process:
	docker build -f Dockerfile.process -t heatwatch-process:latest .

docker-build-service:
	docker build -f Dockerfile.service -t heatwatch-service:latest .

helm-lint:
	$(HELM) lint deploy/process
	$(HELM) lint deploy/service
	$(HELM) template heatwatch-process deploy/process
	$(HELM) template heatwatch-service deploy/service
