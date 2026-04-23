from __future__ import annotations

import datetime as dt
from typing import Any, Literal

from pydantic import BaseModel, Field

AlertClass = Literal["normal", "watch", "alert", "severe", "insufficient_data"]
HeatwaveStatus = Literal["none", "candidate", "active", "insufficient_data"]
HeatwaveCategory = Literal["none", "moderate", "strong", "severe", "extreme", "insufficient_data"]


class MPAAlert(BaseModel):
    mpa_id: str
    name: str
    date: dt.date
    mean_sst: float | None
    max_sst: float | None
    anomaly_value: float | None
    persistence_days: int
    alert_class: AlertClass
    coverage_fraction: float = Field(ge=0.0, le=1.0)
    confidence_note: str
    climatology_mean: float | None = None
    threshold_sst: float | None = None
    threshold_anomaly: float | None = None
    intensity_above_threshold: float | None = None
    normalized_intensity: float | None = None
    heatwave_status: HeatwaveStatus = "none"
    heatwave_category: HeatwaveCategory = "none"
    event_duration_days: int = 0
    event_start_date: dt.date | None = None


class MPATimeseriesPoint(BaseModel):
    mpa_id: str
    name: str
    date: dt.date
    mean_sst: float | None
    max_sst: float | None
    anomaly_value: float | None
    persistence_days: int
    alert_class: AlertClass
    coverage_fraction: float = Field(ge=0.0, le=1.0)
    confidence_note: str
    climatology_mean: float | None = None
    threshold_sst: float | None = None
    threshold_anomaly: float | None = None
    intensity_above_threshold: float | None = None
    normalized_intensity: float | None = None
    heatwave_status: HeatwaveStatus = "none"
    heatwave_category: HeatwaveCategory = "none"
    event_duration_days: int = 0
    event_start_date: dt.date | None = None


class DailyAreaSummary(BaseModel):
    produced_at: dt.datetime
    source_name: str
    mpa_count: int
    latest_date: dt.date
    latest_alert_counts: dict[str, int]
    files: dict[str, str]
    details: dict[str, Any] = Field(default_factory=dict)
