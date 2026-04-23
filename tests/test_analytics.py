from __future__ import annotations

from pathlib import Path

import numpy as np
import xarray as xr
from shapely.geometry import Polygon

from heatwatch.analytics import compute_mpa_timeseries
from heatwatch.config import ThresholdConfig, load_pipeline_config, load_threshold_config
from heatwatch.ingest import clip_daily_grid_to_polygon, load_dataset


def test_analytics_classification_progression(repo_root: Path) -> None:
    config = load_pipeline_config(repo_root / "config" / "pipeline.demo.yaml")
    thresholds = load_threshold_config(config.thresholds_path)
    dataset, _ = load_dataset(config.ingest)
    mpas = __import__("geopandas").read_file(config.mpa_path)
    target = mpas[mpas["mpa_id"] == "mpa-003"].iloc[0]
    clipped = clip_daily_grid_to_polygon(dataset, target.geometry)
    series = compute_mpa_timeseries(
        clipped,
        thresholds,
        mpa_id=target["mpa_id"],
        name=target["name"],
        polygon=target.geometry,
    )
    assert series[-1].alert_class in {"alert", "severe"}
    assert series[-1].persistence_days >= thresholds.alert_persistence_days


def test_analytics_low_risk_area(repo_root: Path) -> None:
    config = load_pipeline_config(repo_root / "config" / "pipeline.demo.yaml")
    thresholds = load_threshold_config(config.thresholds_path)
    dataset, _ = load_dataset(config.ingest)
    mpas = __import__("geopandas").read_file(config.mpa_path)
    target = mpas[mpas["mpa_id"] == "mpa-001"].iloc[0]
    clipped = clip_daily_grid_to_polygon(dataset, target.geometry)
    series = compute_mpa_timeseries(
        clipped,
        thresholds,
        mpa_id=target["mpa_id"],
        name=target["name"],
        polygon=target.geometry,
    )
    assert series[0].alert_class in {"normal", "watch"}


def test_daily_climatology_resets_persistence_after_gaps() -> None:
    thresholds = load_threshold_config(
        Path(__file__).resolve().parents[1] / "config" / "thresholds.demo.yaml"
    )
    time = np.array(
        ["2024-08-01", "2024-08-02", "2024-08-03", "2026-08-01", "2026-08-02", "2026-08-03"],
        dtype="datetime64[ns]",
    )
    dataset = xr.Dataset(
        data_vars={
            "sst": (
                ("time", "lat", "lon"),
                np.array([[[20.0]], [[20.0]], [[20.0]], [[21.0]], [[22.0]], [[23.0]]]),
            ),
        },
        coords={
            "time": time,
            "lat": [35.0],
            "lon": [24.0],
        },
        attrs={"crs": "EPSG:4326"},
    )
    series = compute_mpa_timeseries(
        dataset,
        thresholds,
        mpa_id="synthetic",
        name="Synthetic",
        polygon=Polygon([(23.5, 34.5), (24.5, 34.5), (24.5, 35.5), (23.5, 35.5)]),
        anomaly_mode="daily_climatology",
        baseline_years=(2024, 2024),
        time_range=("2026-08-01T00:00:00Z", "2026-08-03T00:00:00Z"),
    )
    assert [row.anomaly_value for row in series] == [1.0, 2.0, 3.0]
    assert [row.persistence_days for row in series] == [1, 2, 3]


def test_operational_heatwave_detects_active_event_with_categories() -> None:
    thresholds = ThresholdConfig(
        methodology="operational_heatwave",
        minimum_coverage_fraction=0.5,
        heatwave_percentile=90.0,
        heatwave_min_duration_days=5,
        heatwave_max_gap_days=2,
        heatwave_climatology_half_window_days=0,
        minimum_baseline_observations=3,
    )
    time = np.array(
        [
            "2020-08-01",
            "2020-08-02",
            "2020-08-03",
            "2020-08-04",
            "2020-08-05",
            "2020-08-06",
            "2020-08-07",
            "2021-08-01",
            "2021-08-02",
            "2021-08-03",
            "2021-08-04",
            "2021-08-05",
            "2021-08-06",
            "2021-08-07",
            "2022-08-01",
            "2022-08-02",
            "2022-08-03",
            "2022-08-04",
            "2022-08-05",
            "2022-08-06",
            "2022-08-07",
            "2026-08-01",
            "2026-08-02",
            "2026-08-03",
            "2026-08-04",
            "2026-08-05",
            "2026-08-06",
            "2026-08-07",
        ],
        dtype="datetime64[ns]",
    )
    sst = np.array(
        [
            20.0,
            20.0,
            20.0,
            20.0,
            20.0,
            20.0,
            20.0,
            20.5,
            20.5,
            20.5,
            20.5,
            20.5,
            20.5,
            20.5,
            19.5,
            19.5,
            19.5,
            19.5,
            19.5,
            19.5,
            19.5,
            20.5,
            20.7,
            20.9,
            21.1,
            21.4,
            21.7,
            22.0,
        ],
        dtype=float,
    ).reshape((-1, 1, 1))
    dataset = xr.Dataset(
        data_vars={"sst": (("time", "lat", "lon"), sst)},
        coords={"time": time, "lat": [35.0], "lon": [24.0]},
        attrs={"crs": "EPSG:4326"},
    )
    series = compute_mpa_timeseries(
        dataset,
        thresholds,
        mpa_id="synthetic",
        name="Synthetic",
        polygon=Polygon([(23.5, 34.5), (24.5, 34.5), (24.5, 35.5), (23.5, 35.5)]),
        anomaly_mode="daily_climatology",
        baseline_years=(2020, 2022),
        time_range=("2026-08-01T00:00:00Z", "2026-08-07T00:00:00Z"),
    )
    assert [row.heatwave_status for row in series] == ["active"] * 7
    assert series[0].event_start_date and series[0].event_start_date.isoformat() == "2026-08-01"
    assert series[-1].event_duration_days == 7
    assert series[0].heatwave_category == "moderate"
    assert series[2].heatwave_category == "strong"
    assert series[4].heatwave_category == "severe"
    assert series[-1].heatwave_category == "extreme"
    assert series[-1].alert_class == "severe"


def test_operational_heatwave_merges_short_gap_inside_event() -> None:
    thresholds = ThresholdConfig(
        methodology="operational_heatwave",
        minimum_coverage_fraction=0.5,
        heatwave_percentile=90.0,
        heatwave_min_duration_days=5,
        heatwave_max_gap_days=1,
        heatwave_climatology_half_window_days=0,
        minimum_baseline_observations=3,
    )
    time = np.array(
        [
            "2020-08-01",
            "2020-08-02",
            "2020-08-03",
            "2020-08-04",
            "2020-08-05",
            "2020-08-06",
            "2021-08-01",
            "2021-08-02",
            "2021-08-03",
            "2021-08-04",
            "2021-08-05",
            "2021-08-06",
            "2022-08-01",
            "2022-08-02",
            "2022-08-03",
            "2022-08-04",
            "2022-08-05",
            "2022-08-06",
            "2026-08-01",
            "2026-08-02",
            "2026-08-03",
            "2026-08-04",
            "2026-08-05",
            "2026-08-06",
        ],
        dtype="datetime64[ns]",
    )
    sst = np.array(
        [
            20.0,
            20.0,
            20.0,
            20.0,
            20.0,
            20.0,
            20.5,
            20.5,
            20.5,
            20.5,
            20.5,
            20.5,
            19.5,
            19.5,
            19.5,
            19.5,
            19.5,
            19.5,
            20.6,
            20.8,
            20.3,
            20.9,
            21.0,
            21.1,
        ],
        dtype=float,
    ).reshape((-1, 1, 1))
    dataset = xr.Dataset(
        data_vars={"sst": (("time", "lat", "lon"), sst)},
        coords={"time": time, "lat": [35.0], "lon": [24.0]},
        attrs={"crs": "EPSG:4326"},
    )
    series = compute_mpa_timeseries(
        dataset,
        thresholds,
        mpa_id="synthetic",
        name="Synthetic",
        polygon=Polygon([(23.5, 34.5), (24.5, 34.5), (24.5, 35.5), (23.5, 35.5)]),
        anomaly_mode="daily_climatology",
        baseline_years=(2020, 2022),
        time_range=("2026-08-01T00:00:00Z", "2026-08-06T00:00:00Z"),
    )
    assert [row.heatwave_status for row in series] == ["active"] * 6
    assert series[2].heatwave_category == "none"
    assert series[2].alert_class == "watch"
    assert series[-1].event_duration_days == 6
