from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from heatwatch import cli
from heatwatch.api import create_app
from heatwatch.metadata import generate_output_stac_items
from heatwatch.pipeline import run_pipeline


def test_pipeline_outputs_exist(demo_output: Path) -> None:
    assert (demo_output / "areas.parquet").exists()
    assert (demo_output / "timeseries.parquet").exists()
    assert (demo_output / "alerts_latest.parquet").exists()
    assert (demo_output / "manifest.json").exists()
    df = pd.read_parquet(demo_output / "timeseries.parquet")
    assert {"mpa_id", "date", "alert_class"}.issubset(df.columns)


def test_api_endpoints(demo_output: Path) -> None:
    client = TestClient(create_app(demo_output))
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    dates = client.get("/dates")
    assert dates.status_code == 200
    payload = dates.json()
    assert payload["dates"]
    assert payload["latest_date"] == payload["dates"][-1]
    alerts = client.get("/alerts/latest")
    assert alerts.status_code == 200
    assert alerts.json()["type"] == "FeatureCollection"
    features = alerts.json()["features"]
    assert len(features) >= 1
    mpa_id = features[0]["properties"]["mpa_id"]
    timeseries = client.get(f"/timeseries/{mpa_id}")
    assert timeseries.status_code == 200
    root = client.get("/")
    assert root.status_code == 200
    assert "Marine Heat Stress Watch" in root.text


def test_api_historical_date_queries(demo_output: Path) -> None:
    client = TestClient(create_app(demo_output))
    dates_payload = client.get("/dates")
    assert dates_payload.status_code == 200
    selected_date = dates_payload.json()["dates"][0]

    alerts = client.get(f"/alerts/latest?date={selected_date}")
    assert alerts.status_code == 200
    features = alerts.json()["features"]
    assert features
    assert {feature["properties"]["date"] for feature in features} == {selected_date}

    missing_date = client.get("/alerts/latest?date=2099-01-01")
    assert missing_date.status_code == 404
    assert missing_date.json()["detail"] == "No rows found for date='2099-01-01'"

    invalid_date = client.get("/alerts/latest?date=not-a-date")
    assert invalid_date.status_code == 400
    assert invalid_date.json()["detail"] == "Invalid date='not-a-date'. Expected YYYY-MM-DD."


def test_stac_packaging(demo_output: Path, tmp_path: Path) -> None:
    paths = generate_output_stac_items(
        demo_output,
        base_href="https://example.org/heatwatch/demo_output",
        collection_id="demo-marine-heat-stress-watch",
        out_dir=tmp_path,
    )
    assert len(paths) == 2
    assert all(path.exists() for path in paths)


def test_api_missing_output_contract_returns_clear_errors(tmp_path: Path) -> None:
    client = TestClient(create_app(tmp_path))

    health = client.get("/health")
    assert health.status_code == 503
    assert health.json()["detail"] == "manifest.json not found"

    alerts = client.get("/alerts/latest")
    assert alerts.status_code == 404
    assert alerts.json()["detail"] == "alerts_latest.parquet not found"


def test_pipeline_respects_output_and_source_overrides(repo_root: Path, tmp_path: Path) -> None:
    output_dir = tmp_path / "custom-output"
    returned = run_pipeline(
        repo_root / "config" / "pipeline.demo.yaml",
        output_dir_override=output_dir,
        source_name_override="override-source",
    )

    manifest = json.loads((returned / "manifest.json").read_text(encoding="utf-8"))
    assert returned == output_dir.resolve()
    assert manifest["source_name"] == "override-source"
    assert Path(manifest["files"]["areas"]) == returned / "areas.parquet"
    assert Path(manifest["files"]["alerts_latest"]) == returned / "alerts_latest.parquet"


def test_cli_process_env_only_smoke(
    repo_root: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    output_dir = tmp_path / "env-output"
    monkeypatch.setenv(
        "HEATWATCH_PIPELINE_CONFIG",
        str(repo_root / "config" / "pipeline.demo.yaml"),
    )
    monkeypatch.setenv("HEATWATCH_OUTPUT_DIR", str(output_dir))
    monkeypatch.setenv("HEATWATCH_SOURCE_NAME", "env-smoke-source")
    monkeypatch.setattr(sys, "argv", ["heatwatch", "process", "run"])

    cli.main()

    client = TestClient(create_app(output_dir))
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["source_name"] == "env-smoke-source"
    alerts = client.get("/alerts/latest")
    assert alerts.status_code == 200
