# EDITO deployment notes

HeatWatch is packaged for EDITO as three connected products:

- a `process` that computes daily marine heat stress and heatwave outputs
- a `service` that serves the API and lightweight web interface
- a `data` publication step that turns those outputs into STAC-described Parquet assets

This mirrors the EDITO onboarding model for containerized services and processes while keeping the output contract cloud-native and reusable.

## Current architecture mapping

- `Dockerfile.process`
  Batch runtime for the HeatWatch pipeline and optional output publication flow.
- `Dockerfile.service`
  FastAPI runtime for `/health`, `/areas`, `/alerts/latest`, `/timeseries/{mpa_id}`, and `/download/latest`.
- `deploy/process`
  Helm chart for the EDITO-style job flow: input sync, process execution, output sync.
- `deploy/service`
  Helm chart for the containerized web application with readiness checks.
- `src/heatwatch/metadata`
  STAC item generation and optional publication helpers for produced assets.

## Runtime contract

### Process contract

- Input configuration is expected under `/data/input`.
- The default pipeline config path is `/data/input/pipeline.yaml`.
- Outputs are written under `/data/output`.
- Source assets may be mounted directly, discovered through STAC, or downloaded to a local cache before analysis.
- Output filenames remain stable:
  - `areas.parquet`
  - `timeseries.parquet`
  - `alerts_latest.parquet`
  - `manifest.json`

### Service contract

- The service reads exactly one output directory.
- The default runtime output directory is `/data/output`.
- The service does not depend on checked-in demo paths at deployment time.
- Readiness is tied to `/health`, which requires a valid `manifest.json`.

## Environment variables

### Service

- `HEATWATCH_OUTPUT_DIR`
  Output directory served by the API and frontend.
- `HEATWATCH_HOST`
  Service bind host. Default in the container is `0.0.0.0`.
- `HEATWATCH_PORT`
  Service bind port. Default in the container is `8000`.
- `HEATWATCH_LOG_LEVEL`
  Uvicorn log level.

### Process

- `HEATWATCH_PIPELINE_CONFIG`
  Pipeline configuration path. Default in the process container is `/data/input/pipeline.yaml`.
- `HEATWATCH_OUTPUT_DIR`
  Output directory written by the batch run. Default in the process container is `/data/output`.
- `HEATWATCH_SOURCE_NAME`
  Optional manifest/source override for proposal, demo, or deployment labeling.

### STAC packaging and publication

- `HEATWATCH_BASE_HREF`
  Public base URL used when packaging output STAC items.
- `HEATWATCH_COLLECTION_ID`
  Target collection for output STAC packaging or publication.
- `HEATWATCH_API_BASE_URL`
  EDITO API base URL used for item publication.
- `HEATWATCH_ACCESS_TOKEN`
  Token used when posting STAC items to EDITO.

## Helm deployment flow

### Process chart

The process chart implements the safer EDITO batch pattern:

1. An init container syncs the configured input payload into `/data/input`.
2. The main HeatWatch container runs the pipeline using env-driven configuration.
3. After the pipeline succeeds, the same container syncs `/data/output` to the configured object-store path.

This avoids the earlier race condition where an upload sidecar could copy incomplete outputs before the computation finished.

### Service chart

The service chart exposes one container port and keeps `/health` as the readiness probe. It also supports an optional bootstrap init container that syncs a prepared output directory into the mounted service volume before the API starts.

This is the intended EDITO deployment pattern when the service is backed by outputs produced elsewhere rather than by checked-in demo files.

## External dependencies inventory

- STAC APIs or static STAC items for SST or SST-anomaly discovery
- ocean temperature assets in ARCO-friendly formats such as Zarr or local NetCDF
- protected-area geometry sources such as MAPAMED or other GeoJSON/GeoParquet inputs
- S3-compatible or EDITO personal storage for process inputs and outputs
- optional EDITO catalog API access for STAC item publication

## Storage and authentication dependencies

- Service and process containers expect a mounted or synced output location rather than embedded data.
- Process input and output paths are modeled as S3-compatible URIs in the Helm charts.
- EDITO object-storage credentials should be sourced through the platform runtime, for example via refreshed S3 credentials in a launched service or process.
- API publication credentials should be injected through EDITO secrets or other external environment-variable management, not hard-coded into the repository.

## Resource profile

These defaults are intentionally conservative and fit inside the standard EDITO quota envelope unless real-world source sizes require more.

### Service

- Requested CPU: `1`
- CPU limit: `2`
- Requested memory: `2 GiB`
- Memory limit: `4 GiB`
- Temporary storage expectation: low, assuming prepared outputs are already synced

### Process

- Requested CPU: `2`
- CPU limit: `4`
- Requested memory: `4 GiB`
- Memory limit: `8 GiB`
- Temporary storage expectation: source subsets plus generated Parquet outputs under `/data`
- Permanent storage expectation: one output directory per run plus optional STAC artifacts

## EDITO onboarding metadata

### Service metadata block

- `service name`: `heatwatch-edito`
- `version`: `0.1.0`
- `description`: `Interactive marine heat stress and heatwave watch for protected areas, exposing a web map and API based on Parquet and GeoParquet outputs.`
- `homepage URL`: repository or project page when available
- `icon URL`: optional public icon placeholder
- `keywords`: `marine`, `heatwave`, `sst`, `protected-areas`, `biodiversity`, `decision-support`, `ocean`, `api`

### Process metadata block

- `process name`: `heatwatch-edito-process`
- `version`: `0.1.0`
- `description`: `Batch marine heat stress and heatwave pipeline producing reusable Parquet outputs and STAC-ready metadata for protected areas.`
- `keywords`: `marine`, `heatwave`, `pipeline`, `sst`, `protected-areas`, `forecasting`, `catalog`

## Proposal maturity statement

For proposal purposes, HeatWatch should be described as:

- an existing near-final marine heat stress and heatwave application
- already containerized as a service and a process
- already producing reusable cloud-native outputs
- already aligned with the EDITO service plus process plus data architecture
- still needing funded work for adaptation, validation, onboarding, metadata alignment, and operational hardening inside EDITO

## Suggested deployment flow

1. Build and push the process container image.
2. Build and push the service container image.
3. Sync or upload the process input package into the configured S3-compatible input path.
4. Launch the process chart so it writes outputs into the configured output location.
5. Launch the service chart with either:
   - an output bootstrap init step that syncs prepared outputs into `/data/output`, or
   - an equivalent mounted output volume strategy.
6. Generate STAC items for `alerts_latest.parquet` and `timeseries.parquet`.
7. Publish those STAC items into the target EDITO collection when catalog publication is required.
