from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast
from urllib.parse import urlparse

import numpy as np
import requests
import xarray as xr
from pydantic import BaseModel
from pystac import Item
from pystac_client import Client
from shapely import contains_xy
from shapely.geometry import Polygon, box, shape

from heatwatch.config import IngestConfig, VariableMapping
from heatwatch.exceptions import (
    EmptySearchError,
    MissingCRSError,
    MissingVariableError,
    NoDataInPolygonError,
)


@dataclass(slots=True)
class AssetReference:
    href: str
    item_id: str
    collection_id: str | None
    resolved_from: str


class _ResolvedNames(BaseModel):
    temperature: str | None
    anomaly: str | None
    latitude: str
    longitude: str
    time: str


def _load_local_stac_item(path: Path) -> Item:
    return Item.from_file(str(path))


def _resolve_asset_href(href: str, base_path: Path | None) -> str:
    parsed = urlparse(href)
    if parsed.scheme in {"http", "https", "file"}:
        return href
    asset_path = Path(href)
    if asset_path.is_absolute():
        return str(asset_path)
    if base_path is None:
        return str(asset_path)
    return str((base_path / asset_path).resolve())


def _matches_item_filters(item: Item, config: IngestConfig) -> bool:
    if config.item_title_contains:
        title = str(item.properties.get("title", ""))
        if config.item_title_contains.lower() not in title.lower():
            return False
    for key, expected in config.item_property_filters.items():
        value = item.properties.get(key)
        if value is None or str(value) != expected:
            return False
    for key, expected in config.item_property_contains.items():
        value = item.properties.get(key)
        if value is None or expected.lower() not in str(value).lower():
            return False
    return True


def discover_asset(config: IngestConfig) -> AssetReference:
    if config.asset_href:
        return AssetReference(
            href=config.asset_href,
            item_id="direct-asset",
            collection_id=None,
            resolved_from=config.asset_href,
        )
    if config.stac_item_path:
        item_path = Path(config.stac_item_path).resolve()
        item = _load_local_stac_item(item_path)
        asset_key = config.asset_key or next(iter(item.assets.keys()), None)
        if asset_key is None:
            raise EmptySearchError(f"No assets found in local STAC item {item_path}")
        asset = item.assets.get(asset_key)
        if asset is None:
            raise EmptySearchError(
                f"Asset key '{asset_key}' not found in local STAC item {item_path}"
            )
        href = _resolve_asset_href(asset.href, item_path.parent)
        return AssetReference(
            href=href,
            item_id=item.id,
            collection_id=item.collection_id,
            resolved_from=str(item_path),
        )

    assert config.stac_endpoint is not None
    assert config.collection_id is not None
    client = Client.open(config.stac_endpoint)
    collection_id = config.collection_id

    def _search_items(*, use_spatiotemporal_filters: bool) -> list[Item]:
        search = client.search(
            collections=[collection_id],
            bbox=list(config.bbox) if use_spatiotemporal_filters and config.bbox else None,
            datetime="/".join(config.time_range)
            if use_spatiotemporal_filters and config.time_range
            else None,
            limit=200,
        )
        items = [item for item in search.items() if _matches_item_filters(item, config)]
        if config.asset_key is not None:
            items = [item for item in items if config.asset_key in item.assets]
        return items

    items = _search_items(use_spatiotemporal_filters=True)
    if not items and (config.bbox or config.time_range):
        items = _search_items(use_spatiotemporal_filters=False)
    if not items:
        raise EmptySearchError(
            "No STAC items found for collection "
            f"'{config.collection_id}' at '{config.stac_endpoint}' after applying filters."
        )
    items.sort(
        key=lambda item: str(item.datetime or item.properties.get("datetime", "")),
        reverse=True,
    )
    selected = items[0]
    asset_key = config.asset_key or next(iter(selected.assets.keys()), None)
    if asset_key is None:
        raise EmptySearchError(
            "No assets found in STAC item "
            f"'{selected.id}' from collection '{config.collection_id}'."
        )
    asset = selected.assets.get(asset_key)
    if asset is None:
        raise EmptySearchError(
            f"Asset key '{asset_key}' not found in STAC item '{selected.id}'."
        )
    return AssetReference(
        href=asset.href,
        item_id=selected.id,
        collection_id=selected.collection_id,
        resolved_from=config.stac_endpoint,
    )


def _download_to_cache(href: str, cache_dir: Path) -> Path:
    cache_dir.mkdir(parents=True, exist_ok=True)
    destination = cache_dir / Path(urlparse(href).path).name
    response = requests.get(href, timeout=60)
    response.raise_for_status()
    destination.write_bytes(response.content)
    return destination


def _open_dataset(path_or_href: str) -> xr.Dataset:
    suffix = Path(urlparse(path_or_href).path).suffix.lower()
    if suffix == ".zarr" or path_or_href.endswith(".zarr/"):
        try:
            return cast(
                xr.Dataset,
                xr.open_zarr(path_or_href, consolidated=True, zarr_format=2, mask_and_scale=True),
            )
        except Exception:
            return cast(xr.Dataset, xr.open_zarr(path_or_href, mask_and_scale=True))
    if suffix in {".nc", ".nc4", ".cdf"}:
        path = Path(path_or_href)
        if path.exists():
            try:
                return xr.open_dataset(path, engine="h5netcdf", mask_and_scale=True)
            except OSError:
                return xr.open_dataset(path, engine="scipy", mask_and_scale=True)
        raise MissingVariableError(
            "Remote NetCDF assets are not streamed efficiently by this pipeline. "
            "Use a Zarr/STAC ARCO asset or set 'local_cache_path' to download a local copy first."
        )
    path = Path(path_or_href)
    if path.is_dir() and path.suffix == ".zarr":
        return cast(
            xr.Dataset,
            xr.open_zarr(str(path), consolidated=True, zarr_format=2, mask_and_scale=True),
        )
    raise MissingVariableError(
        f"Unsupported asset format for '{path_or_href}'. Expected NetCDF or Zarr."
    )


def _first_existing(candidates: list[str], available: set[str], kind: str) -> str:
    for candidate in candidates:
        if candidate in available:
            return candidate
    raise MissingVariableError(
        f"Could not find {kind}. Tried {candidates}; available={sorted(available)}"
    )


def _first_existing_optional(candidates: list[str], available: set[str]) -> str | None:
    for candidate in candidates:
        if candidate in available:
            return candidate
    return None


def _resolve_names(
    dataset: xr.Dataset,
    mapping: VariableMapping,
    *,
    require_temperature: bool = True,
    require_anomaly: bool = False,
) -> _ResolvedNames:
    variables = {
        str(item)
        for item in set(dataset.data_vars) | set(dataset.coords) | set(dataset.dims)
    }
    temperature = (
        _first_existing(mapping.temperature, variables, "temperature variable")
        if require_temperature
        else _first_existing_optional(mapping.temperature, variables)
    )
    anomaly = (
        _first_existing(mapping.anomaly, variables, "anomaly variable")
        if require_anomaly
        else _first_existing_optional(mapping.anomaly, variables)
    )
    return _ResolvedNames(
        temperature=temperature,
        anomaly=anomaly,
        latitude=_first_existing(mapping.latitude, variables, "latitude coordinate"),
        longitude=_first_existing(mapping.longitude, variables, "longitude coordinate"),
        time=_first_existing(mapping.time, variables, "time coordinate"),
    )


def _ensure_crs(dataset: xr.Dataset, override: str | None) -> str:
    if override:
        dataset.attrs["crs"] = override
        return override
    for key in ("crs", "spatial_ref"):
        value = dataset.attrs.get(key)
        if isinstance(value, str) and value:
            return value
    if "spatial_ref" in dataset:
        spatial_ref = dataset["spatial_ref"]
        value = spatial_ref.attrs.get("crs_wkt") or spatial_ref.attrs.get("spatial_ref")
        if isinstance(value, str) and value:
            dataset.attrs["crs"] = value
            return value
    raise MissingCRSError(
        "Dataset does not expose a CRS. "
        "Set ingest.crs_override or include a CRS attribute."
    )


def load_dataset(config: IngestConfig) -> tuple[xr.Dataset, AssetReference]:
    asset = discover_asset(config)
    path_or_href = asset.href

    def _prepare_path_or_href(href: str) -> str:
        resolved = href
        parsed = urlparse(resolved)
        if parsed.scheme in {"http", "https"} and config.local_cache_path:
            cache_dir = Path(config.local_cache_path).resolve()
            resolved = str(_download_to_cache(resolved, cache_dir))
        elif parsed.scheme == "file":
            resolved = parsed.path
        return resolved

    path_or_href = _prepare_path_or_href(path_or_href)

    dataset = _open_dataset(path_or_href)
    names = _resolve_names(dataset, config.variable_mapping)
    if (
        config.anomaly_mode == "source"
        and names.anomaly is None
        and config.auxiliary_asset_href is None
    ):
        raise MissingVariableError(
            "Could not find an anomaly variable in the source dataset. "
            "Either provide one via 'variable_mapping.anomaly' or switch "
            "'ingest.anomaly_mode' to 'daily_climatology'."
        )
    _ensure_crs(dataset, config.crs_override)

    rename_map = {
        names.temperature: "sst",
        names.latitude: "lat",
        names.longitude: "lon",
        names.time: "time",
    }
    if names.anomaly is not None:
        rename_map[names.anomaly] = "sst_anomaly"
    dataset = dataset.rename(rename_map)
    selected_variables = ["sst"]
    if "sst_anomaly" in dataset:
        selected_variables.append("sst_anomaly")
    dataset = dataset[selected_variables]

    if config.auxiliary_asset_href:
        auxiliary_dataset = _open_dataset(_prepare_path_or_href(config.auxiliary_asset_href))
        auxiliary_mapping = config.auxiliary_variable_mapping or config.variable_mapping
        auxiliary_names = _resolve_names(
            auxiliary_dataset,
            auxiliary_mapping,
            require_temperature=False,
            require_anomaly=True,
        )
        if auxiliary_names.anomaly is None:
            raise MissingVariableError(
                "Could not find an anomaly variable in the auxiliary dataset. "
                "Update 'auxiliary_variable_mapping.anomaly' to match the source."
            )
        auxiliary_rename_map = {
            auxiliary_names.anomaly: "sst_anomaly",
            auxiliary_names.latitude: "lat",
            auxiliary_names.longitude: "lon",
            auxiliary_names.time: "time",
        }
        auxiliary_dataset = auxiliary_dataset.rename(auxiliary_rename_map)[["sst_anomaly"]]
        auxiliary_dataset = auxiliary_dataset.interp(
            time=dataset["time"],
            lat=dataset["lat"],
            lon=dataset["lon"],
            method="nearest",
        )
        dataset = dataset.merge(auxiliary_dataset, compat="override", join="exact")

    sst_units = str(dataset["sst"].attrs.get("units", "")).lower()
    if sst_units in {"k", "kelvin"}:
        dataset["sst"] = dataset["sst"] - 273.15
        dataset["sst"].attrs["units"] = "celsius"
    if dataset["time"].ndim != 1 or dataset["lat"].ndim != 1 or dataset["lon"].ndim != 1:
        raise MissingVariableError(
            "Expected 1D time, lat, and lon coordinates after normalization."
        )
    return dataset.sortby("time"), asset


def clip_daily_grid_to_polygon(dataset: xr.Dataset, polygon: Polygon) -> xr.Dataset:
    if dataset.attrs.get("crs") is None:
        raise MissingCRSError("Dataset CRS is missing before clipping.")
    minx, miny, maxx, maxy = polygon.bounds
    subset = dataset.sel(lat=slice(miny, maxy), lon=slice(minx, maxx))
    if subset.sizes.get("lat", 0) == 0 or subset.sizes.get("lon", 0) == 0:
        raise NoDataInPolygonError("Polygon does not intersect the data grid extent.")
    lon_values = subset["lon"].values
    lat_values = subset["lat"].values
    xs, ys = np.meshgrid(lon_values, lat_values)
    inclusion_mask = contains_xy(polygon.buffer(1e-9), xs, ys)
    if not bool(np.any(inclusion_mask)):
        raise NoDataInPolygonError("Polygon does not contain any raster cell centers.")
    masked = subset.where(inclusion_mask)
    masked.attrs.update(dataset.attrs)
    masked.attrs["coverage_mask"] = "generated_from_polygon"
    masked.attrs["polygon_bbox"] = list(box(*polygon.bounds).bounds)
    return masked


def geometry_from_geojson(obj: dict[str, Any]) -> Polygon:
    geometry = shape(obj)
    if not isinstance(geometry, Polygon):
        geometry = geometry.convex_hull
    return geometry
