from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field, model_validator
from typing_extensions import Self

from heatwatch.exceptions import ConfigurationError


class VariableMapping(BaseModel):
    temperature: list[str] = Field(default_factory=lambda: ["analysed_sst", "sst"])
    anomaly: list[str] = Field(default_factory=lambda: ["sst_anomaly"])
    latitude: list[str] = Field(default_factory=lambda: ["lat", "latitude", "y"])
    longitude: list[str] = Field(default_factory=lambda: ["lon", "longitude", "x"])
    time: list[str] = Field(default_factory=lambda: ["time"])


class IngestConfig(BaseModel):
    asset_href: str | None = None
    auxiliary_asset_href: str | None = None
    stac_endpoint: str | None = None
    collection_id: str | None = None
    stac_item_path: str | None = None
    asset_key: str | None = None
    item_title_contains: str | None = None
    item_property_filters: dict[str, str] = Field(default_factory=dict)
    item_property_contains: dict[str, str] = Field(default_factory=dict)
    bbox: tuple[float, float, float, float] | None = None
    time_range: tuple[str, str] | None = None
    local_cache_path: str | None = None
    variable_mapping: VariableMapping = Field(default_factory=VariableMapping)
    auxiliary_variable_mapping: VariableMapping | None = None
    crs_override: str | None = None
    anomaly_mode: Literal["source", "daily_climatology"] = "source"
    baseline_years: tuple[int, int] | None = None

    @model_validator(mode="after")
    def validate_source(self) -> Self:
        if self.asset_href is None and self.stac_item_path is None and self.stac_endpoint is None:
            raise ConfigurationError(
                "Configure either 'asset_href', 'stac_item_path', or 'stac_endpoint'."
            )
        if self.stac_endpoint and self.collection_id is None:
            raise ConfigurationError("'collection_id' is required when using 'stac_endpoint'.")
        if self.baseline_years and self.baseline_years[0] > self.baseline_years[1]:
            raise ConfigurationError("'baseline_years' must be ordered as [start_year, end_year].")
        return self


class ThresholdConfig(BaseModel):
    methodology: Literal["screening", "operational_heatwave"] = "screening"
    watch_anomaly: float = 0.8
    alert_anomaly: float = 1.5
    severe_anomaly: float = 2.2
    watch_persistence_days: int = 1
    alert_persistence_days: int = 3
    severe_persistence_days: int = 5
    minimum_coverage_fraction: float = 0.5
    heatwave_percentile: float = 90.0
    heatwave_min_duration_days: int = 5
    heatwave_max_gap_days: int = 2
    heatwave_climatology_half_window_days: int = 5
    minimum_baseline_observations: int = 5

    @model_validator(mode="after")
    def validate_thresholds(self) -> Self:
        if not 0.0 < self.heatwave_percentile < 100.0:
            raise ConfigurationError("'heatwave_percentile' must be between 0 and 100.")
        if self.watch_persistence_days < 1:
            raise ConfigurationError("'watch_persistence_days' must be at least 1.")
        if self.alert_persistence_days < self.watch_persistence_days:
            raise ConfigurationError(
                "'alert_persistence_days' must be >= 'watch_persistence_days'."
            )
        if self.severe_persistence_days < self.alert_persistence_days:
            raise ConfigurationError(
                "'severe_persistence_days' must be >= 'alert_persistence_days'."
            )
        if self.heatwave_min_duration_days < 1:
            raise ConfigurationError("'heatwave_min_duration_days' must be at least 1.")
        if self.heatwave_max_gap_days < 0:
            raise ConfigurationError("'heatwave_max_gap_days' must be >= 0.")
        if self.heatwave_climatology_half_window_days < 0:
            raise ConfigurationError(
                "'heatwave_climatology_half_window_days' must be >= 0."
            )
        if self.minimum_baseline_observations < 1:
            raise ConfigurationError("'minimum_baseline_observations' must be at least 1.")
        return self


class MPAConfig(BaseModel):
    path: str | None = None
    url: str | None = None
    local_cache_path: str | None = None
    id_field: str = "mpa_id"
    name_field: str = "name"
    bbox: tuple[float, float, float, float] | None = None
    simplify_tolerance: float | None = None
    max_features: int | None = None

    @model_validator(mode="after")
    def validate_source(self) -> Self:
        if self.path is None and self.url is None:
            raise ConfigurationError("Either 'mpa.path' or 'mpa.url' must be configured.")
        return self


class PipelineConfig(BaseModel):
    ingest: IngestConfig
    thresholds_path: str
    mpa_path: str | None = None
    mpa: MPAConfig | None = None
    output_dir: str
    source_name: str = "unknown"

    @model_validator(mode="after")
    def validate_mpa_source(self) -> Self:
        if self.mpa is None and self.mpa_path is None:
            raise ConfigurationError("Either 'mpa_path' or 'mpa' must be configured.")
        return self

    @property
    def mpa_source(self) -> MPAConfig:
        if self.mpa is not None:
            return self.mpa
        assert self.mpa_path is not None
        return MPAConfig(path=self.mpa_path)


def _load_yaml(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle)
    if not isinstance(data, dict):
        raise ConfigurationError(f"Expected YAML object in {path}")
    return data


def _resolve_path(path_value: str, base_dir: Path) -> str:
    path = Path(path_value)
    if path.is_absolute():
        return str(path)
    return str((base_dir / path).resolve())


def _resolve_if_local(path_value: str, base_dir: Path) -> str:
    if "://" in path_value:
        return path_value
    return _resolve_path(path_value, base_dir)


def load_pipeline_config(path: str | Path) -> PipelineConfig:
    config_path = Path(path).resolve()
    data = _load_yaml(config_path)
    base_dir = config_path.parent
    if "mpa_path" in data:
        data["mpa_path"] = _resolve_path(str(data["mpa_path"]), base_dir)
    mpa = data.get("mpa")
    if isinstance(mpa, dict):
        if "path" in mpa:
            mpa["path"] = _resolve_path(str(mpa["path"]), base_dir)
        if "local_cache_path" in mpa:
            mpa["local_cache_path"] = _resolve_path(str(mpa["local_cache_path"]), base_dir)
        data["mpa"] = mpa
    if "output_dir" in data:
        data["output_dir"] = _resolve_path(str(data["output_dir"]), base_dir)
    if "thresholds_path" in data:
        data["thresholds_path"] = _resolve_path(str(data["thresholds_path"]), base_dir)
    ingest = data.get("ingest", {})
    if not isinstance(ingest, dict):
        raise ConfigurationError("Expected 'ingest' to be a mapping in pipeline configuration.")
    if "asset_href" in ingest:
        ingest["asset_href"] = _resolve_if_local(str(ingest["asset_href"]), base_dir)
    if "auxiliary_asset_href" in ingest:
        ingest["auxiliary_asset_href"] = _resolve_if_local(
            str(ingest["auxiliary_asset_href"]),
            base_dir,
        )
    if "stac_item_path" in ingest:
        ingest["stac_item_path"] = _resolve_path(str(ingest["stac_item_path"]), base_dir)
    if "local_cache_path" in ingest:
        ingest["local_cache_path"] = _resolve_path(str(ingest["local_cache_path"]), base_dir)
    data["ingest"] = ingest
    return PipelineConfig.model_validate(data)


def load_threshold_config(path: str | Path) -> ThresholdConfig:
    return ThresholdConfig.model_validate(_load_yaml(Path(path).resolve()))
