from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import geopandas as gpd
import pandas as pd
import pystac
from shapely.geometry import mapping

GeometryDict = dict[str, Any]


def _asset_media_type(path: Path) -> str:
    if path.suffix == ".parquet":
        return "application/vnd.apache.parquet"
    if path.suffix == ".json":
        return "application/json"
    return "application/octet-stream"


def _href(base_href: str, path: Path) -> str:
    return f"{base_href.rstrip('/')}/{path.name}"


def _bbox_and_geometry(areas_path: Path) -> tuple[list[float], GeometryDict]:
    gdf = gpd.read_parquet(areas_path)
    union = gdf.union_all()
    return list(union.bounds), mapping(union)


def generate_output_stac_items(
    output_dir: Path,
    *,
    base_href: str,
    collection_id: str,
    out_dir: Path,
) -> list[Path]:
    output_dir = output_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    latest_path = output_dir / "alerts_latest.parquet"
    timeseries_path = output_dir / "timeseries.parquet"
    manifest_path = output_dir / "manifest.json"
    areas_path = output_dir / "areas.parquet"
    bbox, geometry = _bbox_and_geometry(areas_path)
    timeseries = pd.read_parquet(timeseries_path)
    start = pd.to_datetime(timeseries["date"]).min().to_pydatetime().replace(tzinfo=timezone.utc)
    end = pd.to_datetime(timeseries["date"]).max().to_pydatetime().replace(tzinfo=timezone.utc)

    item_paths: list[Path] = []
    specs = [
        ("heatwatch-alerts-latest", latest_path, "Latest HeatWatch alert layer"),
        ("heatwatch-timeseries", timeseries_path, "HeatWatch per-MPA daily timeseries"),
    ]
    for item_id, asset_path, title in specs:
        item = pystac.Item(
            id=item_id,
            geometry=geometry,
            bbox=bbox,
            datetime=end,
            properties={
                "start_datetime": start.isoformat(),
                "end_datetime": end.isoformat(),
                "title": title,
                "created": datetime.now(tz=timezone.utc).isoformat(),
                "heatwatch:source_manifest": _href(base_href, manifest_path),
            },
        )
        item.collection_id = collection_id
        item.add_asset(
            "data",
            pystac.Asset(
                href=_href(base_href, asset_path),
                title=asset_path.name,
                media_type=_asset_media_type(asset_path),
                roles=["data"],
            ),
        )
        item.add_asset(
            "manifest",
            pystac.Asset(
                href=_href(base_href, manifest_path),
                title="manifest.json",
                media_type="application/json",
                roles=["metadata"],
            ),
        )
        out_path = out_dir / f"{item_id}.json"
        item.save_object(dest_href=str(out_path))
        item_paths.append(out_path)

    catalog = pystac.Catalog(
        id="heatwatch-output-catalog",
        description="HeatWatch output assets ready for EDITO catalog publication.",
    )
    collection = pystac.Collection(
        id=collection_id,
        description="HeatWatch output collection",
        extent=pystac.Extent(
            pystac.SpatialExtent([bbox]),
            pystac.TemporalExtent([[start, end]]),
        ),
        title="HeatWatch Outputs",
    )
    catalog.add_child(collection)
    for item_path in item_paths:
        collection.add_item(pystac.Item.from_file(str(item_path)))
    catalog.normalize_hrefs(str(out_dir / "catalog"))
    catalog.save(catalog_type=pystac.CatalogType.SELF_CONTAINED)
    return item_paths
