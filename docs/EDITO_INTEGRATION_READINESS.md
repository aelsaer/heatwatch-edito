# EDITO Integration Readiness

This document lists the concrete steps required to move `heatwatch-edito` from its current state to a level that is credibly ready for EDITO integration under Call #1.

## Purpose

The goal is not to claim that the application is already fully deployed on EDITO today. The goal is to make it true that:

- the application already exists as a mature codebase,
- it already follows the EDITO `process + service + data` model,
- the remaining funded work is mainly adaptation, validation, onboarding, and operational hardening.

## Current Position

The repository is already strong enough to support a proposal because it includes:

- a Python analytics pipeline,
- a FastAPI service and lightweight web UI,
- Dockerfiles for the batch process and service,
- Helm charts for process and service deployment,
- STAC-aware ingestion and metadata packaging,
- Parquet and GeoParquet-style outputs,
- tests and science notes,
- active Datalab access.

It is not yet ready to claim fully onboarded operational readiness on EDITO.

## Definition of Integration-Ready

For this project, "integration-ready" means all of the following are true:

1. The service and process are containerized and deployable from Docker image or Dockerfile.
2. All operational runtime settings are configurable through environment variables.
3. Input, output, and storage behavior are explicit and compatible with EDITO personal storage / S3-style workflows.
4. Outputs are reusable cloud-native assets with clear metadata and STAC packaging.
5. External dependencies and resource requirements are documented.
6. The service and process can be demonstrated locally and in Datalab-like conditions.
7. The project is documented as a mature integration candidate rather than a research prototype.

## Workstream 1: Repository and Source Control

### Objective

Keep the active development repository under project control while preparing for later EDITO contribution workflows.

### Required Steps

1. Keep the source of truth in a private GitHub repository.
2. Commit the current codebase with clear history and tags.
3. Add a release-oriented branch strategy:
   - `main` for stable work,
   - `edito-integration` for onboarding work,
   - short-lived feature branches for specific fixes.
4. Prepare for a later mirror or copy into Mercator Ocean GitLab if required by contribution tooling.
5. Add a short `CONTRIBUTING.md` or developer workflow note if multi-person work is expected.

### Acceptance Criteria

- The codebase is recoverable, versioned, and reviewable.
- There is a stable branch that can be referenced in the proposal.
- There is a clear path to expose a public or shared integration branch later if needed.

## Workstream 2: Runtime Configuration via Environment Variables

### Objective

Meet the EDITO requirement that all operational parameters are externally configurable.

### Required Steps

1. Define an environment-variable contract for the service:
   - `HEATWATCH_OUTPUT_DIR`
   - `HEATWATCH_HOST`
   - `HEATWATCH_PORT`
   - `HEATWATCH_LOG_LEVEL`
   - `HEATWATCH_BASE_URL` if needed
2. Define an environment-variable contract for the process:
   - `HEATWATCH_PIPELINE_CONFIG`
   - `HEATWATCH_INPUT_DIR`
   - `HEATWATCH_OUTPUT_DIR`
   - `HEATWATCH_BASE_HREF`
   - `HEATWATCH_COLLECTION_ID`
   - `HEATWATCH_SOURCE_NAME`
3. Remove assumptions that only work with local demo paths.
4. Make CLI defaults compatible with EDITO mounts and environment variables.
5. Document all variables in one place.

### Acceptance Criteria

- No required runtime path, endpoint, or credential is hard-coded.
- The service can start from environment variables alone.
- The process can run from environment variables alone.
- The required variables can be copied directly into `add-your-service` and process forms.

## Workstream 3: Container Hardening

### Objective

Keep both images small, reproducible, and suitable for cloud-native execution.

### Required Steps

1. Remove demo outputs, caches, and unnecessary data from Docker build context.
2. Ensure the service image contains only code and runtime dependencies needed to serve outputs.
3. Ensure the process image contains only code and runtime dependencies needed to run the batch pipeline.
4. Review image size and keep it below the 1 GB guidance.
5. Add `.dockerignore` rules if needed to exclude notebooks, caches, outputs, and test artifacts.
6. Verify that images build cleanly from the repository root.

### Acceptance Criteria

- Both images build reproducibly.
- Images do not embed large datasets.
- Images are clearly separated by responsibility.

## Workstream 4: Storage and Output Contract

### Objective

Make process and service behavior explicitly compatible with EDITO personal storage and S3-style sync patterns.

### Required Steps

1. Define one canonical input contract for the process:
   - config file location,
   - optional downloaded source assets,
   - optional polygon assets.
2. Define one canonical output contract:
   - `areas.parquet`
   - `timeseries.parquet`
   - `alerts_latest.parquet`
   - `manifest.json`
   - optional STAC item directory
3. Make the service read from exactly one output directory.
4. Document how the process writes to temporary storage and then syncs to persistent storage.
5. Document how the service reads outputs after they are produced.
6. Ensure paths are consistent across local use, Docker use, Helm use, and EDITO forms.

### Acceptance Criteria

- A user can explain exactly where inputs come from and where outputs go.
- The process and service do not depend on hidden local directories.
- The storage model maps naturally to EDITO `My Files` or S3-style storage.

## Workstream 5: Process Deployment Hardening

### Objective

Make the batch job safe, deterministic, and compatible with EDITO process expectations.

### Required Steps

1. Review the process Helm chart.
2. Ensure the sequence is correct:
   - input download or mount,
   - processing,
   - output upload or persistence after processing completes.
3. Remove any behavior where output synchronization can happen before processing is finished.
4. Ensure process failure exits clearly with useful logs.
5. Ensure process inputs and outputs are documented in Helm values.
6. Add process metadata and example values aligned with EDITO expectations.

### Acceptance Criteria

- The process run order is unambiguous and safe.
- Failures are visible in logs and not silently swallowed.
- The process can be described as a reusable onboarding-ready computation function.

## Workstream 6: Service Deployment Hardening

### Objective

Make the web service easy to onboard using `add-your-service`.

### Required Steps

1. Verify the service starts from `Dockerfile.service`.
2. Keep the service exposed on a single port, currently `8000`.
3. Ensure readiness is based on a real health endpoint.
4. Remove hidden reliance on local demo outputs.
5. Prepare a final service metadata block:
   - service name,
   - version,
   - description,
   - homepage URL,
   - icon URL,
   - keywords.
6. Prepare the final environment variable list for `add-your-service`.

### Acceptance Criteria

- The service can be described field-by-field in the EDITO onboarding form.
- The service can be launched from Dockerfile or from a pushed image.
- The service reads configured output data without manual patching.

## Workstream 7: ARCO and Metadata Readiness

### Objective

Ensure produced datasets are clearly reusable and aligned with cloud-native practices.

### Required Steps

1. Keep output assets in Parquet and GeoParquet where appropriate.
2. Make the `manifest.json` stable and self-explanatory.
3. Ensure STAC item generation works on produced outputs.
4. Document the relationship between process outputs and published data assets.
5. Clearly describe the collection and item model used for publication.

### Acceptance Criteria

- Outputs are clearly reusable as EDITO data assets.
- A reviewer can see how the process produces `data`, not just a web interface.

## Workstream 8: External Dependency Inventory

### Objective

Satisfy EDITO's expectation that the project declares the external systems it depends on.

### Required Steps

1. Document all external dependencies in a dedicated section of the docs:
   - STAC endpoints,
   - NOAA or Copernicus or EDITO datasets,
   - MAPAMED or equivalent polygon sources,
   - personal storage or S3-compatible storage,
   - authentication requirements,
   - optional external APIs.
2. Separate required dependencies from optional ones.
3. Document fallback behavior only if it is explicit and safe.

### Acceptance Criteria

- A reviewer can see exactly what the application depends on.
- There are no hidden operational assumptions.

## Workstream 9: Resource Requirement Statement

### Objective

Show that the project can fit within standard EDITO quotas or justify why it cannot.

### Required Steps

1. Document expected resources for the service:
   - requested CPU,
   - maximum CPU,
   - requested memory,
   - maximum memory.
2. Document expected resources for the process:
   - requested CPU,
   - maximum CPU,
   - requested memory,
   - maximum memory,
   - temporary storage,
   - permanent storage.
3. Keep the first version conservative.
4. Add justification if any configuration may exceed the default quotas.

### Acceptance Criteria

- The proposal includes credible quota expectations.
- There is no unexplained resource inflation.

## Workstream 10: Testing and Verification

### Objective

Demonstrate maturity through repeatable verification.

### Required Steps

1. Strengthen ingestion tests:
   - mocked STAC response,
   - explicit failure cases,
   - variable and CRS validation.
2. Strengthen analytics tests:
   - threshold boundaries,
   - persistence logic,
   - heatwave methodology behavior.
3. Strengthen API tests:
   - endpoint schema checks,
   - latest alerts structure,
   - timeseries contract.
4. Add Docker build verification to CI if possible.
5. Add Helm render or lint verification to CI if possible.
6. Add a small end-to-end smoke test against prepared outputs.

### Acceptance Criteria

- Behavior changes are covered by tests.
- CI checks validate more than Python unit tests alone.

## Workstream 11: Datalab and EDITO Execution Proof

### Objective

Show that the application is not theoretical and has already been explored in the target ecosystem.

### Required Steps

1. Keep evidence of Datalab access.
2. Record screenshots or notes of:
   - service catalog access,
   - process catalog access,
   - existing marine heatwave process exploration,
   - storage and secret-management pages where relevant.
3. Launch a development environment such as `Vscode-python` in Datalab.
4. Validate token and storage commands inside the Datalab environment.
5. Capture one simple runbook for storage interaction and service startup.

### Acceptance Criteria

- The proposal can state that Datalab access has already been obtained and used.
- There is evidence of practical interaction with the target platform.

## Workstream 12: Proposal Packaging

### Objective

Present the project as a mature integration candidate.

### Required Steps

1. Describe the application as an existing near-final solution.
2. Explain that funded work focuses on:
   - adaptation to EDITO contribution workflows,
   - storage alignment,
   - metadata alignment,
   - deployment hardening,
   - validation in Datalab.
3. Avoid claiming full production onboarding has already been completed.
4. Include clear deliverables:
   - onboarded process,
   - onboarded service,
   - reusable data outputs,
   - STAC metadata,
   - open technical components and documentation.
5. Include screenshots, architecture diagram, and demo evidence if available.

### Acceptance Criteria

- The proposal positions the project honestly and strongly.
- The gap between current maturity and funded work is clear and credible.

## Workstream 13: Optional Public Demo

### Objective

Improve reviewer confidence through a stable public demonstration.

### Required Steps

1. Deploy the service outside EDITO on a stable public host.
2. Serve prepared outputs rather than depending on fragile live computation.
3. Provide one reliable public URL.
4. Include screenshots in the proposal even if the live demo is not referenced directly.

### Acceptance Criteria

- The demo is stable and not embarrassing during review.
- The demo supports the proposal without over-claiming platform readiness.

## Immediate Action Plan

The fastest route to higher readiness is:

1. Finalize full environment-variable configuration.
2. Harden process and service storage contracts.
3. Slim and verify Docker images.
4. Clean and expand deployment docs.
5. Improve tests and CI coverage.
6. Produce Datalab execution evidence.
7. Prepare contribution-tool onboarding once access is enabled.

## Minimum Proposal Claim

At proposal submission time, the project should be able to claim:

- The tool already exists and is containerized.
- The tool already produces reusable outputs.
- The architecture already matches the EDITO `process + service + data` model.
- Datalab access has already been obtained.
- The funded work is required mainly for adaptation, validation, onboarding, and operational hardening.

## Final Readiness Check

Before claiming integration-ready maturity, confirm that the answer to each question is `yes`:

1. Can the process run from environment-configured inputs and outputs?
2. Can the service run from environment-configured outputs?
3. Are the Docker images reproducible and slim?
4. Are output assets cloud-native and metadata-ready?
5. Are dependencies and resource needs documented?
6. Are local and Datalab-like runs demonstrated?
7. Are deployment forms for service and process already drafted?
8. Is the project described as a mature integration candidate with realistic remaining work?

If the answer to any of these questions is `no`, the project is still proposal-ready but not yet fully integration-ready.
