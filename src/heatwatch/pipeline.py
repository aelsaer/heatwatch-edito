from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd
import requests

from heatwatch.analytics import compute_mpa_timeseries
from heatwatch.config import MPAConfig, load_pipeline_config, load_threshold_config
from heatwatch.exceptions import NoDataInPolygonError
from heatwatch.ingest import clip_daily_grid_to_polygon, load_dataset
from heatwatch.models import DailyAreaSummary


def _naive_timestamp(value: str) -> pd.Timestamp:
    timestamp = pd.Timestamp(value)
    if timestamp.tzinfo is not None:
        return timestamp.tz_convert(None)
    return timestamp


def _load_remote_geojson(source: MPAConfig) -> gpd.GeoDataFrame:
    assert source.url is not None
    response = requests.get(source.url, timeout=120)
    response.raise_for_status()
    payload = response.json()
    if source.local_cache_path:
        cache_path = Path(source.local_cache_path)
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(payload), encoding="utf-8")
    return gpd.GeoDataFrame.from_features(payload["features"], crs="EPSG:4326")


def _load_mpas(source: MPAConfig) -> tuple[gpd.GeoDataFrame, dict[str, Any]]:
    if source.url:
        gdf = _load_remote_geojson(source)
        resolved_from = source.url
        source_kind = "url"
    else:
        assert source.path is not None
        gdf = gpd.read_file(source.path)
        resolved_from = source.path
        source_kind = "path"

    rename_map = {
        source.id_field: "mpa_id",
        source.name_field: "name",
    }
    gdf = gdf.rename(columns=rename_map)
    required_columns = {"mpa_id", "name"}
    missing = required_columns - set(gdf.columns)
    if missing:
        raise ValueError(f"Missing required MPA columns: {sorted(missing)}")
    gdf["mpa_id"] = gdf["mpa_id"].astype(str)
    gdf["name"] = gdf["name"].astype(str)
    if gdf.crs is None:
        gdf = gdf.set_crs("EPSG:4326")
    gdf = gdf.to_crs("EPSG:4326")
    gdf = gdf[gdf.geometry.notnull()].copy()
    if source.bbox:
        minx, miny, maxx, maxy = source.bbox
        gdf = gdf.cx[minx:maxx, miny:maxy]  # type: ignore[misc]
    if source.simplify_tolerance:
        gdf["geometry"] = gdf.geometry.simplify(source.simplify_tolerance, preserve_topology=True)
    if source.max_features is not None:
        gdf = gdf.sort_values("name").head(source.max_features)
    return gdf.reset_index(drop=True), {
        "source_kind": source_kind,
        "resolved_from": resolved_from,
        "feature_count": int(len(gdf)),
        "bbox_filter": list(source.bbox) if source.bbox else None,
    }


def _subset_dataset_for_analysis(
    dataset: Any,
    *,
    time_range: tuple[str, str] | None,
    anomaly_mode: str,
    baseline_years: tuple[int, int] | None,
    history_days: int,
    needs_baseline_reference: bool,
    baseline_window_days: int,
) -> Any:
    if time_range is None:
        return dataset

    times = pd.to_datetime(dataset["time"].values)
    start = _naive_timestamp(time_range[0])
    end = _naive_timestamp(time_range[1])
    analysis_start = start - pd.Timedelta(days=max(history_days - 1, 0))
    keep_mask = (times >= analysis_start) & (times <= end)

    if needs_baseline_reference or anomaly_mode == "daily_climatology":
        if baseline_years is None:
            baseline_mask = times.year < start.year
        else:
            baseline_mask = (times.year >= baseline_years[0]) & (times.year <= baseline_years[1])
        required_month_days = np.array(
            pd.date_range(
                analysis_start - pd.Timedelta(days=baseline_window_days),
                end + pd.Timedelta(days=baseline_window_days),
                freq="D",
            ).strftime("%m-%d"),
            dtype=object,
        )
        baseline_mask &= np.isin(times.strftime("%m-%d"), required_month_days)
        keep_mask |= baseline_mask

    indexes = np.flatnonzero(keep_mask)
    if len(indexes) == 0:
        raise RuntimeError(
            "No time slices matched the requested analysis window. "
            "Check ingest.time_range against the source dataset coverage."
        )
    return dataset.isel(time=indexes)


def _write_manifest(output_dir: Path, summary: DailyAreaSummary) -> None:
    with (output_dir / "manifest.json").open("w", encoding="utf-8") as handle:
        json.dump(summary.model_dump(mode="json"), handle, indent=2)


def run_pipeline(
    pipeline_config_path: str | Path,
    *,
    output_dir_override: str | Path | None = None,
    source_name_override: str | None = None,
) -> Path:
    config = load_pipeline_config(pipeline_config_path)
    if output_dir_override is not None:
        config = config.model_copy(
            update={"output_dir": str(Path(output_dir_override).resolve())}
        )
    if source_name_override is not None:
        config = config.model_copy(update={"source_name": source_name_override})
    thresholds = load_threshold_config(config.thresholds_path)
    output_dir = Path(config.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    dataset, asset = load_dataset(config.ingest)
    history_days = max(
        thresholds.watch_persistence_days,
        thresholds.alert_persistence_days,
        thresholds.severe_persistence_days,
    )
    baseline_window_days = 0
    needs_baseline_reference = False
    if thresholds.methodology == "operational_heatwave":
        history_days = max(
            history_days,
            thresholds.heatwave_min_duration_days + thresholds.heatwave_max_gap_days,
        )
        baseline_window_days = thresholds.heatwave_climatology_half_window_days
        needs_baseline_reference = True
    dataset = _subset_dataset_for_analysis(
        dataset,
        time_range=config.ingest.time_range,
        anomaly_mode=config.ingest.anomaly_mode,
        baseline_years=config.ingest.baseline_years,
        history_days=history_days,
        needs_baseline_reference=needs_baseline_reference,
        baseline_window_days=baseline_window_days,
    )
    mpas, mpa_details = _load_mpas(config.mpa_source)

    timeseries_rows: list[dict[str, Any]] = []
    latest_rows: list[dict[str, Any]] = []
    area_rows = mpas.copy()
    skipped: list[str] = []

    for row in mpas.itertuples(index=False):
        try:
            clipped = clip_daily_grid_to_polygon(dataset, row.geometry)
            series = compute_mpa_timeseries(
                clipped,
                thresholds,
                mpa_id=str(row.mpa_id),
                name=str(row.name),
                polygon=row.geometry,
                anomaly_mode=config.ingest.anomaly_mode,
                baseline_years=config.ingest.baseline_years,
                time_range=config.ingest.time_range,
            )
        except NoDataInPolygonError:
            skipped.append(str(row.mpa_id))
            continue
        as_dicts = [point.model_dump(mode="json") for point in series]
        timeseries_rows.extend(as_dicts)
        latest = dict(as_dicts[-1])
        latest_rows.append(latest)

    timeseries_df = pd.DataFrame(timeseries_rows)
    if timeseries_df.empty:
        raise RuntimeError(
            "No timeseries rows were produced. Check the MPA extent and source data."
        )
    latest_df = pd.DataFrame(latest_rows)

    latest_gdf = area_rows.merge(latest_df, on=["mpa_id", "name"], how="inner")
    latest_gdf = gpd.GeoDataFrame(latest_gdf, geometry="geometry", crs="EPSG:4326")
    latest_gdf.to_parquet(output_dir / "alerts_latest.parquet", index=False)
    area_rows.to_parquet(output_dir / "areas.parquet", index=False)
    timeseries_df.to_parquet(output_dir / "timeseries.parquet", index=False)

    latest_date = pd.to_datetime(timeseries_df["date"]).max().date()
    alert_counts = Counter(str(item) for item in latest_df["alert_class"])
    summary = DailyAreaSummary(
        produced_at=datetime.now(tz=timezone.utc),
        source_name=config.source_name,
        mpa_count=int(len(latest_df)),
        latest_date=latest_date,
        latest_alert_counts=dict(alert_counts),
        files={
            "areas": str(output_dir / "areas.parquet"),
            "timeseries": str(output_dir / "timeseries.parquet"),
            "alerts_latest": str(output_dir / "alerts_latest.parquet"),
            "source_asset": asset.href,
            "skipped_mpas": ",".join(skipped),
        },
        details={
            "source_collection_id": asset.collection_id,
            "source_item_id": asset.item_id,
            "source_resolved_from": asset.resolved_from,
            "methodology": thresholds.methodology,
            "anomaly_mode": config.ingest.anomaly_mode,
            "baseline_years": (
                list(config.ingest.baseline_years) if config.ingest.baseline_years else None
            ),
            "time_range": list(config.ingest.time_range) if config.ingest.time_range else None,
            "heatwave_settings": {
                "percentile": thresholds.heatwave_percentile,
                "min_duration_days": thresholds.heatwave_min_duration_days,
                "max_gap_days": thresholds.heatwave_max_gap_days,
                "climatology_half_window_days": thresholds.heatwave_climatology_half_window_days,
                "minimum_baseline_observations": thresholds.minimum_baseline_observations,
            }
            if thresholds.methodology == "operational_heatwave"
            else None,
            "mpa_source": mpa_details,
        },
    )
    _write_manifest(output_dir, summary)
    return output_dir
