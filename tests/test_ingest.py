from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pystac
import pytest
import xarray as xr
from shapely.geometry import Polygon

from heatwatch.config import IngestConfig, load_pipeline_config
from heatwatch.exceptions import EmptySearchError, MissingCRSError, MissingVariableError
from heatwatch.ingest import clip_daily_grid_to_polygon, discover_asset, load_dataset


def test_discover_local_asset(repo_root: Path) -> None:
    config = load_pipeline_config(repo_root / "config" / "pipeline.demo.yaml")
    asset = discover_asset(config.ingest)
    assert asset.href.endswith("sst_demo.nc")
    assert asset.item_id == "demo-sst-2025-08"


def test_load_dataset_normalizes_names(repo_root: Path) -> None:
    config = load_pipeline_config(repo_root / "config" / "pipeline.demo.yaml")
    dataset, _ = load_dataset(config.ingest)
    assert set(dataset.data_vars) == {"sst", "sst_anomaly"}
    assert set(dataset.coords) >= {"time", "lat", "lon"}


def test_clip_polygon(repo_root: Path) -> None:
    config = load_pipeline_config(repo_root / "config" / "pipeline.demo.yaml")
    dataset, _ = load_dataset(config.ingest)
    polygon = Polygon([(23.1, 34.2), (24.0, 34.2), (24.0, 35.1), (23.1, 35.1)])
    clipped = clip_daily_grid_to_polygon(dataset, polygon)
    assert clipped.sizes["time"] == dataset.sizes["time"]
    assert bool(clipped["sst"].notnull().any())


def test_missing_crs_raises(tmp_path: Path, repo_root: Path) -> None:
    demo_path = repo_root / "data" / "demo" / "sst_demo.nc"
    ds = xr.open_dataset(demo_path, engine="h5netcdf")
    ds.attrs.pop("crs", None)
    out = tmp_path / "bad.nc"
    ds.to_netcdf(out, engine="h5netcdf")
    item_path = tmp_path / "item.json"
    item = json.loads((repo_root / "data" / "demo" / "stac" / "item.json").read_text())
    item["assets"]["data"]["href"] = str(out)
    item_path.write_text(json.dumps(item), encoding="utf-8")
    config_text = f"""
ingest:
  stac_item_path: {item_path}
  asset_key: data
thresholds_path: {repo_root / 'config' / 'thresholds.demo.yaml'}
mpa_path: {repo_root / 'data' / 'demo' / 'mpas.geojson'}
output_dir: {tmp_path / 'out'}
"""
    pipeline_path = tmp_path / "pipeline.yaml"
    pipeline_path.write_text(config_text, encoding="utf-8")
    config = load_pipeline_config(pipeline_path)
    with pytest.raises(MissingCRSError):
        load_dataset(config.ingest)


def test_missing_variable_raises(tmp_path: Path, repo_root: Path) -> None:
    demo_path = repo_root / "data" / "demo" / "sst_demo.nc"
    ds = xr.open_dataset(demo_path, engine="h5netcdf").drop_vars("sst_anomaly")
    out = tmp_path / "bad.nc"
    ds.to_netcdf(out, engine="h5netcdf")
    item_path = tmp_path / "item.json"
    item = json.loads((repo_root / "data" / "demo" / "stac" / "item.json").read_text())
    item["assets"]["data"]["href"] = str(out)
    item_path.write_text(json.dumps(item), encoding="utf-8")
    config_text = f"""
ingest:
  stac_item_path: {item_path}
  asset_key: data
thresholds_path: {repo_root / 'config' / 'thresholds.demo.yaml'}
mpa_path: {repo_root / 'data' / 'demo' / 'mpas.geojson'}
output_dir: {tmp_path / 'out'}
"""
    pipeline_path = tmp_path / "pipeline.yaml"
    pipeline_path.write_text(config_text, encoding="utf-8")
    config = load_pipeline_config(pipeline_path)
    with pytest.raises(MissingVariableError):
        load_dataset(config.ingest)


def test_daily_climatology_mode_allows_missing_anomaly(tmp_path: Path, repo_root: Path) -> None:
    demo_path = repo_root / "data" / "demo" / "sst_demo.nc"
    ds = xr.open_dataset(demo_path, engine="h5netcdf").drop_vars("sst_anomaly")
    out = tmp_path / "climatology.nc"
    ds.to_netcdf(out, engine="h5netcdf")
    item_path = tmp_path / "item.json"
    item = json.loads((repo_root / "data" / "demo" / "stac" / "item.json").read_text())
    item["assets"]["data"]["href"] = str(out)
    item_path.write_text(json.dumps(item), encoding="utf-8")
    config_text = f"""
ingest:
  stac_item_path: {item_path}
  asset_key: data
  anomaly_mode: daily_climatology
thresholds_path: {repo_root / 'config' / 'thresholds.demo.yaml'}
mpa_path: {repo_root / 'data' / 'demo' / 'mpas.geojson'}
output_dir: {tmp_path / 'out'}
"""
    pipeline_path = tmp_path / "pipeline.yaml"
    pipeline_path.write_text(config_text, encoding="utf-8")
    config = load_pipeline_config(pipeline_path)
    dataset, _ = load_dataset(config.ingest)
    assert set(dataset.data_vars) == {"sst"}


def test_empty_search_raises(tmp_path: Path) -> None:
    bad_item = {
        "type": "Feature",
        "stac_version": "1.0.0",
        "stac_extensions": [],
        "id": "empty-item",
        "properties": {"datetime": "2025-08-10T00:00:00Z"},
        "bbox": [0, 0, 1, 1],
        "geometry": {"type": "Polygon", "coordinates": [[[0,0],[1,0],[1,1],[0,1],[0,0]]]},
        "assets": {},
        "links": []
    }
    item_path = tmp_path / "empty.json"
    item_path.write_text(json.dumps(bad_item), encoding="utf-8")
    config = IngestConfig(stac_item_path=str(item_path))
    with pytest.raises(EmptySearchError):
        discover_asset(config)


def test_discover_asset_from_mocked_stac_search(monkeypatch: pytest.MonkeyPatch) -> None:
    search_calls: list[dict[str, object | None]] = []
    item = pystac.Item(
        id="latest-stac-item",
        geometry={
            "type": "Polygon",
            "coordinates": [[[23.0, 34.0], [24.0, 34.0], [24.0, 35.0], [23.0, 35.0], [23.0, 34.0]]],
        },
        bbox=[23.0, 34.0, 24.0, 35.0],
        datetime=datetime(2025, 8, 10, tzinfo=timezone.utc),
        properties={"title": "Operational SST"},
    )
    item.collection_id = "demo-collection"
    item.add_asset(
        "data",
        pystac.Asset(
            href="https://example.org/heatwatch/latest.zarr",
            media_type="application/vnd+zarr",
            roles=["data"],
        ),
    )

    class FakeSearch:
        def __init__(self, items: list[pystac.Item]) -> None:
            self._items = items

        def items(self) -> list[pystac.Item]:
            return self._items

    class FakeClient:
        def search(self, **kwargs: object | None) -> FakeSearch:
            search_calls.append(kwargs)
            if kwargs.get("bbox") is not None or kwargs.get("datetime") is not None:
                return FakeSearch([])
            return FakeSearch([item])

    monkeypatch.setattr("heatwatch.ingest.stac.Client.open", lambda endpoint: FakeClient())

    config = IngestConfig(
        stac_endpoint="https://example.org/stac",
        collection_id="demo-collection",
        asset_key="data",
        bbox=(23.0, 34.0, 24.0, 35.0),
        time_range=("2025-08-01", "2025-08-31"),
    )
    asset = discover_asset(config)

    assert asset.href == "https://example.org/heatwatch/latest.zarr"
    assert asset.item_id == "latest-stac-item"
    assert asset.collection_id == "demo-collection"
    assert len(search_calls) == 2
    assert search_calls[0]["bbox"] == [23.0, 34.0, 24.0, 35.0]
    assert search_calls[0]["datetime"] == "2025-08-01/2025-08-31"
    assert search_calls[1]["bbox"] is None
    assert search_calls[1]["datetime"] is None
