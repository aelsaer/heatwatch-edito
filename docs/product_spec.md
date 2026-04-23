# Product specification

## Product name
Marine Heat Stress Watch for EDITO

## Primary users
- Marine protected area managers
- Coastal biodiversity analysts
- Local adaptation planners

## MVP user-facing outputs
- Map of pilot MPAs with current alert class
- Per-MPA timeseries of daily SST and anomaly values
- Downloadable latest-alert GeoParquet asset
- JSON API for machine-to-machine use

## MVP endpoints
- `GET /health`
- `GET /areas`
- `GET /alerts/latest`
- `GET /timeseries/{mpa_id}`
- `GET /download/latest`
