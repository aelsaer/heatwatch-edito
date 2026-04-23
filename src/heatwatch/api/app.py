from __future__ import annotations

import json
from pathlib import Path
from typing import Any, cast

import geopandas as gpd
import pandas as pd
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

from heatwatch.web.assets import load_index_html

JsonDict = dict[str, Any]


def _read_geojson(path: Path) -> JsonDict:
    gdf = gpd.read_parquet(path)
    return cast(JsonDict, json.loads(gdf.to_json()))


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
    def areas() -> JSONResponse:
        path = base / "areas.parquet"
        if not path.exists():
            raise HTTPException(status_code=404, detail="areas.parquet not found")
        latest = pd.read_parquet(base / "alerts_latest.parquet")[["mpa_id", "alert_class", "date"]]
        gdf = gpd.read_parquet(path).merge(latest, on="mpa_id", how="left")
        return JSONResponse(content=cast(JsonDict, json.loads(gdf.to_json())))

    @app.get("/alerts/latest")
    def latest_alerts() -> JSONResponse:
        path = base / "alerts_latest.parquet"
        if not path.exists():
            raise HTTPException(status_code=404, detail="alerts_latest.parquet not found")
        return JSONResponse(content=_read_geojson(path))

    @app.get("/timeseries/{mpa_id}")
    def timeseries(mpa_id: str) -> list[JsonDict]:
        path = base / "timeseries.parquet"
        if not path.exists():
            raise HTTPException(status_code=404, detail="timeseries.parquet not found")
        df = pd.read_parquet(path)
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
