# heatwatch-edito

Marine Heat Stress Watch for the European Digital Twin Ocean (EDITO).

This repository delivers a functional end-to-end MVP with:

- a **batch process** that ingests sea surface temperature data from a STAC item or STAC API
- support for **direct public NetCDF/Zarr assets** when the source is not wrapped in STAC
- a **container-ready web service** that serves both an API and a lightweight map-based UI
- **GeoParquet/Parquet outputs** that match EDITO's cloud-native data patterns
- **STAC metadata packaging** for publishing produced outputs into the EDITO catalog
- **Helm charts** for service and process deployment following the EDITO playground model

## Repository layout

```text
src/heatwatch/ingest      STAC discovery and dataset ingestion
src/heatwatch/analytics   Alert scoring and aggregation
src/heatwatch/api         FastAPI routes
src/heatwatch/web         Static frontend
src/heatwatch/metadata    STAC and EDITO catalog helpers
deploy/service            Helm chart for the web service
deploy/process            Helm chart for the batch job
notebooks                 Demo notebook
data/demo                 Demo MPA geometry, STAC item, and SST dataset
config                    Pipeline and threshold configuration
```

## Quickstart

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e .[dev]
make run-process-local
make run-service-local
```

Open `http://127.0.0.1:8000` after the service starts.

## Real-data quickstart

Run the public-source configuration based on:

- **NOAA Coral Reef Watch** daily SST and SST anomaly subset downloads
- **MAPAMED** protected-area polygons for the eastern Mediterranean

```bash
PYTHONPATH=src python -m heatwatch.cli process run \
  --pipeline-config config/pipeline.real.noaa-crw.yaml

PYTHONPATH=src python -m heatwatch.cli serve \
  --output-dir real_output \
  --host 127.0.0.1 \
  --port 8000
```

The configured real-data window currently targets `2026-04-06` through `2026-04-19` over an eastern Mediterranean bounding box. Update the ERDDAP subset URLs and MPA bbox in `config/pipeline.real.noaa-crw.yaml` to move the watch area or refresh the date window.

## Exact local run commands

Generate demo outputs:

```bash
PYTHONPATH=src HEATWATCH_PIPELINE_CONFIG=config/pipeline.demo.yaml \
python -m heatwatch.cli process run
```

Start the API and web interface:

```bash
PYTHONPATH=src HEATWATCH_OUTPUT_DIR=demo_output HEATWATCH_HOST=127.0.0.1 HEATWATCH_PORT=8000 \
python -m heatwatch.cli serve
```

Generate STAC metadata for produced outputs:

```bash
PYTHONPATH=src HEATWATCH_OUTPUT_DIR=demo_output \
HEATWATCH_BASE_HREF=https://example.org/heatwatch/demo_output \
HEATWATCH_COLLECTION_ID=demo-marine-heat-stress-watch \
python -m heatwatch.cli package-stac --out-dir demo_output/stac
```

Run tests:

```bash
PYTHONPATH=src pytest -q
```

## Runtime configuration

The deployment interface is environment-first. Runtime precedence is:

1. explicit CLI arguments
2. `HEATWATCH_*` environment variables
3. safe local defaults

Common service variables:

- `HEATWATCH_OUTPUT_DIR`
- `HEATWATCH_HOST`
- `HEATWATCH_PORT`
- `HEATWATCH_LOG_LEVEL`

Common process variables:

- `HEATWATCH_PIPELINE_CONFIG`
- `HEATWATCH_OUTPUT_DIR`
- `HEATWATCH_SOURCE_NAME`

STAC packaging and publication variables:

- `HEATWATCH_BASE_HREF`
- `HEATWATCH_COLLECTION_ID`
- `HEATWATCH_API_BASE_URL`
- `HEATWATCH_ACCESS_TOKEN`

## Configuration patterns

- `config/pipeline.demo.yaml`: tiny checked-in demo dataset with synthetic anomaly values
- `config/pipeline.edito.example.yaml`: example STAC configuration for EDITO/Copernicus-style assets
- `config/pipeline.real.noaa-crw.yaml`: runnable public-source configuration using NOAA Coral Reef Watch plus MAPAMED
- `config/pipeline.real.medsea.yaml`: operational heatwave configuration for Mediterranean ARCO-style SST archives with multi-year baseline support
- `config/thresholds.operational.yaml`: seasonally varying percentile-threshold settings for event-based heatwave detection

## How the MVP works

1. A pipeline configuration file points either to a **local STAC item JSON**, a **live STAC endpoint**, or a **direct public asset URL**.
2. The ingestion module resolves the data asset, opens the dataset, optionally merges an auxiliary anomaly dataset, validates CRS and required variables, and clips the grid to each MPA polygon.
3. The analytics module computes daily area summaries and can run either:
   - a lightweight `screening` methodology based on anomaly persistence, or
   - an `operational_heatwave` methodology based on climatology, percentile thresholds, event duration, short-gap merging, and daily heatwave categories.
4. The pipeline writes:
   - `areas.parquet`
   - `timeseries.parquet`
   - `alerts_latest.parquet`
   - `manifest.json`
5. The service reads those files and exposes:
   - `GET /health`
   - `GET /areas`
   - `GET /alerts/latest`
   - `GET /timeseries/{mpa_id}`
   - `GET /download/latest`

## EDITO integration path

HeatWatch is structured around the same three EDITO-facing building blocks used by the platform:

- a `process` for daily or on-demand marine heat stress computation
- a `service` for the API and map-based interface
- a `data` publication step for STAC-described Parquet outputs

This repo follows that model directly:

- `deploy/process` packages the daily HeatWatch batch job as a Kubernetes Job with S3-style input/output paths
- `deploy/service` packages the API/UI as a Kubernetes Deployment, Service, and Ingress
- `src/heatwatch/metadata` generates STAC Items for the output Parquet assets so they can be published into the EDITO data catalog

See `docs/EDITO_DEPLOYMENT.md` for the step-by-step deployment and catalog publication flow.
