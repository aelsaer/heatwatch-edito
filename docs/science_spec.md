# Science specification

The pipeline now supports two analysis modes:

- `screening`: the original anomaly-plus-persistence watch logic used by the tiny demo dataset.
- `operational_heatwave`: an event-based marine heatwave diagnostic built around a seasonally varying climatology and threshold.

## Inputs
- Daily sea surface temperature grid in latitude/longitude coordinates
- Daily SST anomaly grid aligned to the same geometry
- Polygon boundaries representing marine protected areas

## Spatial aggregation logic
For each MPA and each day:
1. Clip the grid to the MPA geometry.
2. Compute area-level summary metrics on valid grid-cell centers inside the polygon:
   - mean SST
   - max SST
   - mean SST anomaly
   - valid coverage fraction

## Screening methodology
1. Compute persistence as the number of consecutive days up to the current day where anomaly >= watch threshold.
2. Assign alert class:
   - `insufficient_data` if coverage fraction < minimum coverage threshold
   - `severe` if anomaly >= severe anomaly threshold and persistence >= severe persistence threshold
   - `alert` if anomaly >= alert anomaly threshold and persistence >= alert persistence threshold
   - `watch` if anomaly >= watch anomaly threshold and persistence >= watch persistence threshold
   - `normal` otherwise

## Operational heatwave methodology
1. Build an MPA-level baseline time series from either:
   - configured baseline years, or
   - all dates prior to the requested output window.
2. For each target calendar day, compute:
   - a climatological mean SST
   - a seasonally varying heatwave threshold defined as the configured percentile of baseline SST values inside a configurable day-of-year window
3. Derive operational metrics:
   - `anomaly_value = mean_sst - climatology_mean`
   - `intensity_above_threshold = mean_sst - threshold_sst`
   - `normalized_intensity = anomaly_value / (threshold_sst - climatology_mean)`
4. Detect heatwave events on the analysis window:
   - exceedance requires `mean_sst > threshold_sst`
   - short gaps up to the configured maximum are merged into the same event
   - events become active once they last at least the configured minimum duration
5. Assign daily Hobday-style categories for active events:
   - `moderate` when normalized intensity >= 1
   - `strong` when normalized intensity >= 2
   - `severe` when normalized intensity >= 3
   - `extreme` when normalized intensity >= 4
6. Collapse those operational diagnostics into the existing outward-facing alert buckets:
   - `watch` for active moderate events or short-lived candidates
   - `alert` for active strong events
   - `severe` for active severe or extreme events
   - `normal` when no event is present
   - `insufficient_data` when coverage or baseline support is inadequate

## Assumptions
- The dataset is already regridded and quality controlled.
- The anomaly variable is provided by the source dataset or by a pre-processing stage when using `screening`.
- Operational heatwave mode is applied to area-mean SST rather than to each raster cell independently.
- CRS must be explicit on the dataset (for the demo data this is `EPSG:4326`).

## Caveats
- Area-weighting is uniform by grid-cell center and does not account for spherical geometry.
- The seasonal threshold is estimated from the baseline rows retained by the pipeline windowing configuration.
- The operational mode is designed for deployment-grade event tracking, but not for regulatory reporting without domain-partner sign-off.
