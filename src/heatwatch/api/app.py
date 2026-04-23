from __future__ import annotations

import json
from pathlib import Path
from typing import Any, cast

import geopandas as gpd
import pandas as pd
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

from heatwatch.web.assets import load_index_html

JsonDict = dict[str, Any]


def _read_geojson(path: Path) -> JsonDict:
    gdf = gpd.read_parquet(path)
    return cast(JsonDict, json.loads(gdf.to_json()))


def _read_dataframe(path: Path, missing_detail: str) -> pd.DataFrame:
    if not path.exists():
        raise HTTPException(status_code=404, detail=missing_detail)
    return pd.read_parquet(path)


def _read_geodataframe(path: Path, missing_detail: str) -> gpd.GeoDataFrame:
    if not path.exists():
        raise HTTPException(status_code=404, detail=missing_detail)
    return gpd.read_parquet(path)


def _normalize_date(value: str) -> str:
    try:
        normalized = pd.Timestamp(value).date().isoformat()
        return str(normalized)
    except (TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid date='{value}'. Expected YYYY-MM-DD.",
        ) from exc


def _load_timeseries(base: Path) -> pd.DataFrame:
    df = _read_dataframe(base / "timeseries.parquet", "timeseries.parquet not found").copy()
    df["date"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")
    return df


def _alerts_for_date(base: Path, selected_date: str | None) -> gpd.GeoDataFrame:
    if selected_date is None:
        return _read_geodataframe(base / "alerts_latest.parquet", "alerts_latest.parquet not found")

    normalized_date = _normalize_date(selected_date)
    areas = _read_geodataframe(base / "areas.parquet", "areas.parquet not found")
    timeseries = _load_timeseries(base)
    daily = timeseries[timeseries["date"] == normalized_date].copy()
    if daily.empty:
        raise HTTPException(status_code=404, detail=f"No rows found for date='{normalized_date}'")
    overlap = [column for column in daily.columns if column in areas.columns and column != "mpa_id"]
    merged = areas.merge(
        daily.drop(columns=["geometry", *overlap], errors="ignore"),
        on="mpa_id",
        how="inner",
        suffixes=("_area", ""),
    )
    return gpd.GeoDataFrame(merged, geometry="geometry", crs=areas.crs)


def create_app(output_dir: str | Path) -> FastAPI:
    base = Path(output_dir).resolve()
    app = FastAPI(title="HeatWatch EDITO")

    @app.get("/health")
    def health() -> JsonDict:
        manifest_path = base / "manifest.json"
        if not manifest_path.exists():
            raise HTTPException(status_code=503, detail="manifest.json not found")
        manifest = cast(JsonDict, json.loads(manifest_path.read_text(encoding="utf-8")))
        return {
            "status": "ok",
            "output_dir": str(base),
            "source_name": manifest["source_name"],
            "latest_date": manifest["latest_date"],
            "mpa_count": manifest["mpa_count"],
            "latest_alert_counts": manifest.get("latest_alert_counts", {}),
            "details": manifest.get("details", {}),
            "files": manifest["files"],
        }

    @app.get("/areas")
    def areas(date: str | None = Query(default=None)) -> JSONResponse:
        if date is not None:
            gdf = _alerts_for_date(base, date)
            return JSONResponse(content=cast(JsonDict, json.loads(gdf.to_json())))
        latest = _read_dataframe(base / "alerts_latest.parquet", "alerts_latest.parquet not found")[
            ["mpa_id", "alert_class", "date"]
        ]
        gdf = _read_geodataframe(base / "areas.parquet", "areas.parquet not found").merge(
            latest,
            on="mpa_id",
            how="left",
        )
        return JSONResponse(content=cast(JsonDict, json.loads(gdf.to_json())))

    @app.get("/dates")
    def available_dates() -> JsonDict:
        timeseries = _load_timeseries(base)
        dates = sorted(timeseries["date"].dropna().astype(str).unique().tolist())
        return {
            "dates": dates,
            "latest_date": dates[-1] if dates else None,
        }

    @app.get("/alerts/latest")
    def latest_alerts(date: str | None = Query(default=None)) -> JSONResponse:
        alerts = _alerts_for_date(base, date)
        return JSONResponse(content=cast(JsonDict, json.loads(alerts.to_json())))

    @app.get("/timeseries/{mpa_id}")
    def timeseries(mpa_id: str) -> list[JsonDict]:
        df = _load_timeseries(base)
        subset = df[df["mpa_id"] == mpa_id].sort_values("date")
        if subset.empty:
            raise HTTPException(status_code=404, detail=f"No rows found for mpa_id='{mpa_id}'")
        return cast(list[JsonDict], json.loads(subset.to_json(orient="records", date_format="iso")))

    @app.get("/download/latest")
    def download_latest() -> FileResponse:
        path = base / "alerts_latest.parquet"
        if not path.exists():
            raise HTTPException(status_code=404, detail="alerts_latest.parquet not found")
        return FileResponse(path, media_type="application/vnd.apache.parquet", filename=path.name)

    @app.get("/", response_class=HTMLResponse)
    def root() -> str:
        return load_index_html()

    return app
