from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

import numpy as np
import pandas as pd
import xarray as xr
from shapely.geometry import Polygon

from heatwatch.config import ThresholdConfig
from heatwatch.exceptions import NoDataInPolygonError
from heatwatch.models import (
    AlertClass,
    HeatwaveCategory,
    HeatwaveStatus,
    MPATimeseriesPoint,
)


@dataclass(slots=True)
class OperationalSeries:
    climatology_mean: list[float | None]
    threshold_sst: list[float | None]
    threshold_anomaly: list[float | None]
    anomaly_value: list[float | None]
    intensity_above_threshold: list[float | None]
    normalized_intensity: list[float | None]
    event_active: list[bool]
    candidate: list[bool]
    event_duration_days: list[int]
    event_start_date: list[date | None]
    heatwave_status: list[HeatwaveStatus]
    heatwave_category: list[HeatwaveCategory]
    persistence_days: list[int]


def _safe_float(value: float | np.floating[Any] | None) -> float | None:
    if value is None:
        return None
    numeric = float(value)
    if np.isnan(numeric):
        return None
    return numeric


def _screening_classify(
    anomaly_value: float | None,
    persistence_days: int,
    coverage_fraction: float,
    thresholds: ThresholdConfig,
) -> AlertClass:
    if coverage_fraction < thresholds.minimum_coverage_fraction or anomaly_value is None:
        return "insufficient_data"
    if (
        anomaly_value >= thresholds.severe_anomaly
        and persistence_days >= thresholds.severe_persistence_days
    ):
        return "severe"
    if (
        anomaly_value >= thresholds.alert_anomaly
        and persistence_days >= thresholds.alert_persistence_days
    ):
        return "alert"
    if (
        anomaly_value >= thresholds.watch_anomaly
        and persistence_days >= thresholds.watch_persistence_days
    ):
        return "watch"
    return "normal"


def _operational_category(
    normalized_intensity: float | None,
    *,
    event_active: bool,
    reference_ready: bool,
) -> HeatwaveCategory:
    if not reference_ready:
        return "insufficient_data"
    if not event_active or normalized_intensity is None or normalized_intensity < 1.0:
        return "none"
    if normalized_intensity >= 4.0:
        return "extreme"
    if normalized_intensity >= 3.0:
        return "severe"
    if normalized_intensity >= 2.0:
        return "strong"
    return "moderate"


def _operational_classify(
    *,
    heatwave_status: HeatwaveStatus,
    heatwave_category: HeatwaveCategory,
    coverage_fraction: float,
    reference_ready: bool,
    thresholds: ThresholdConfig,
) -> AlertClass:
    if coverage_fraction < thresholds.minimum_coverage_fraction or not reference_ready:
        return "insufficient_data"
    if heatwave_status == "active":
        if heatwave_category in {"severe", "extreme"}:
            return "severe"
        if heatwave_category == "strong":
            return "alert"
        return "watch"
    if heatwave_status == "candidate":
        return "watch"
    return "normal"


def _confidence_note(
    coverage_fraction: float,
    alert_class: AlertClass,
    *,
    methodology: str,
    heatwave_status: HeatwaveStatus = "none",
    heatwave_category: HeatwaveCategory = "none",
) -> str:
    if coverage_fraction < 0.5:
        return "Low confidence due to limited grid-cell coverage within the polygon."
    if methodology == "operational_heatwave":
        if heatwave_status == "active":
            if heatwave_category in {"severe", "extreme"}:
                return (
                    "Operational heatwave event is active and currently in a high-intensity "
                    f"{heatwave_category} category."
                )
            if heatwave_category == "strong":
                return "Operational heatwave event is active with strong daily intensity."
            return (
                "Operational heatwave event is active relative to the seasonal "
                "climatology and threshold."
            )
        if heatwave_status == "candidate":
            return (
                "Temperatures exceed the seasonal threshold, but the minimum event "
                "duration has not yet been met."
            )
        if heatwave_status == "insufficient_data":
            return "Operational heatwave status could not be determined from the available data."
        return "No active operational heatwave event is detected relative to the seasonal baseline."
    if alert_class in {"alert", "severe"}:
        return "High confidence: sustained anomalous warming over the monitored area."
    if alert_class == "watch":
        return "Moderate confidence: warming conditions persist but remain below alert level."
    return "High confidence: conditions remain within configured screening thresholds."


def _iter_daily_indexes(dataset: xr.Dataset) -> Iterable[int]:
    return range(dataset.sizes["time"])


def _baseline_rows(
    dates: list[date],
    mean_sst_values: list[float | None],
    *,
    baseline_years: tuple[int, int] | None,
    time_range: tuple[str, str] | None,
) -> list[tuple[date, float]]:
    output_start = pd.Timestamp(time_range[0]).date() if time_range is not None else None
    rows: list[tuple[date, float]] = []
    for current_date, mean_sst in zip(dates, mean_sst_values, strict=True):
        if mean_sst is None:
            continue
        if baseline_years is not None:
            if baseline_years[0] <= current_date.year <= baseline_years[1]:
                rows.append((current_date, mean_sst))
            continue
        if output_start is not None and current_date >= output_start:
            continue
        rows.append((current_date, mean_sst))
    return rows


def _reference_day_of_year(current_date: date) -> int:
    return date(2000, current_date.month, current_date.day).timetuple().tm_yday


def _compute_daily_climatology_anomalies(
    dates: list[date],
    mean_sst_values: list[float | None],
    *,
    baseline_years: tuple[int, int] | None,
    time_range: tuple[str, str] | None,
) -> list[float | None]:
    baseline_map: dict[str, list[float]] = {}
    for current_date, baseline_mean_sst in _baseline_rows(
        dates,
        mean_sst_values,
        baseline_years=baseline_years,
        time_range=time_range,
    ):
        baseline_map.setdefault(current_date.strftime("%m-%d"), []).append(baseline_mean_sst)

    anomalies: list[float | None] = []
    for current_date, mean_sst in zip(dates, mean_sst_values, strict=True):
        climatology = baseline_map.get(current_date.strftime("%m-%d"))
        if mean_sst is None:
            anomalies.append(None)
            continue
        if not climatology:
            anomalies.append(None)
            continue
        anomalies.append(mean_sst - float(np.mean(climatology)))
    return anomalies


def _compute_operational_reference_series(
    dates: list[date],
    mean_sst_values: list[float | None],
    thresholds: ThresholdConfig,
    *,
    baseline_years: tuple[int, int] | None,
    time_range: tuple[str, str] | None,
) -> tuple[list[float | None], list[float | None]]:
    baseline = _baseline_rows(
        dates,
        mean_sst_values,
        baseline_years=baseline_years,
        time_range=time_range,
    )
    if not baseline:
        size = len(dates)
        return [None] * size, [None] * size

    baseline_doy = np.array(
        [_reference_day_of_year(current_date) for current_date, _ in baseline],
        dtype=int,
    )
    baseline_values = np.array([value for _, value in baseline], dtype=float)
    climatology_mean: list[float | None] = []
    threshold_sst: list[float | None] = []

    for current_date in dates:
        target_doy = _reference_day_of_year(current_date)
        distances = np.abs(baseline_doy - target_doy)
        circular_distances = np.minimum(distances, 366 - distances)
        window_values = baseline_values[
            circular_distances <= thresholds.heatwave_climatology_half_window_days
        ]
        if len(window_values) < thresholds.minimum_baseline_observations:
            climatology_mean.append(None)
            threshold_sst.append(None)
            continue
        climatology_mean.append(float(np.mean(window_values)))
        threshold_sst.append(float(np.percentile(window_values, thresholds.heatwave_percentile)))
    return climatology_mean, threshold_sst


def _output_mask(dates: list[date], time_range: tuple[str, str] | None) -> list[bool]:
    if time_range is None:
        return [True for _ in dates]
    start = pd.Timestamp(time_range[0]).date()
    end = pd.Timestamp(time_range[1]).date()
    return [start <= current_date <= end for current_date in dates]


def _analysis_mask(
    dates: list[date],
    *,
    baseline_years: tuple[int, int] | None,
    time_range: tuple[str, str] | None,
) -> list[bool]:
    if time_range is None:
        return [True for _ in dates]
    if baseline_years is None:
        return [True for _ in dates]
    output_start = pd.Timestamp(time_range[0]).date()
    return [
        not (
            current_date < output_start
            and baseline_years[0] <= current_date.year <= baseline_years[1]
        )
        for current_date in dates
    ]


def _merge_short_gaps(flags: list[bool], max_gap_days: int) -> list[bool]:
    if max_gap_days == 0:
        return list(flags)
    merged = list(flags)
    index = 0
    while index < len(merged):
        if merged[index]:
            index += 1
            continue
        gap_start = index
        while index < len(merged) and not merged[index]:
            index += 1
        gap_end = index
        if (
            gap_start > 0
            and gap_end < len(merged)
            and merged[gap_start - 1]
            and merged[gap_end]
            and gap_end - gap_start <= max_gap_days
        ):
            for gap_index in range(gap_start, gap_end):
                merged[gap_index] = True
    return merged


def _split_contiguous_indexes(dates: list[date], indexes: list[int]) -> list[list[int]]:
    if not indexes:
        return []
    segments: list[list[int]] = [[indexes[0]]]
    for index in indexes[1:]:
        previous_index = segments[-1][-1]
        if dates[index] == dates[previous_index] + timedelta(days=1):
            segments[-1].append(index)
            continue
        segments.append([index])
    return segments


def _compute_operational_series(
    dates: list[date],
    mean_sst_values: list[float | None],
    coverage_values: list[float],
    thresholds: ThresholdConfig,
    *,
    baseline_years: tuple[int, int] | None,
    time_range: tuple[str, str] | None,
) -> OperationalSeries:
    size = len(dates)
    climatology_mean, threshold_sst = _compute_operational_reference_series(
        dates,
        mean_sst_values,
        thresholds,
        baseline_years=baseline_years,
        time_range=time_range,
    )
    threshold_anomaly: list[float | None] = [None] * size
    anomaly_value: list[float | None] = [None] * size
    intensity_above_threshold: list[float | None] = [None] * size
    normalized_intensity: list[float | None] = [None] * size
    event_active = [False] * size
    candidate = [False] * size
    event_duration_days = [0] * size
    event_start_date: list[date | None] = [None] * size
    heatwave_status: list[HeatwaveStatus] = ["none"] * size
    heatwave_category: list[HeatwaveCategory] = ["none"] * size
    persistence_days = [0] * size
    analysis_mask = _analysis_mask(dates, baseline_years=baseline_years, time_range=time_range)
    reference_ready_for_detection = [False] * size

    exceedance = [False] * size
    for index in range(size):
        mean_sst = mean_sst_values[index]
        climatology = climatology_mean[index]
        threshold = threshold_sst[index]
        if mean_sst is not None and climatology is not None:
            anomaly_value[index] = mean_sst - climatology
        if threshold is not None and climatology is not None:
            threshold_anomaly[index] = threshold - climatology
        if mean_sst is not None and threshold is not None:
            intensity_above_threshold[index] = mean_sst - threshold
        current_anomaly = anomaly_value[index]
        current_threshold_anomaly = threshold_anomaly[index]
        if (
            current_anomaly is not None
            and current_threshold_anomaly is not None
            and current_threshold_anomaly > 0.0
        ):
            normalized_intensity[index] = current_anomaly / current_threshold_anomaly
        current_intensity = intensity_above_threshold[index]
        reference_ready_for_detection[index] = bool(
            analysis_mask[index]
            and coverage_values[index] >= thresholds.minimum_coverage_fraction
            and mean_sst is not None
            and climatology is not None
            and threshold is not None
        )
        exceedance[index] = bool(
            reference_ready_for_detection[index]
            and current_intensity is not None
            and current_intensity > 0.0
        )

    analysis_indexes = [
        index for index, include in enumerate(reference_ready_for_detection) if include
    ]
    for segment in _split_contiguous_indexes(dates, analysis_indexes):
        merged_segment = _merge_short_gaps(
            [exceedance[index] for index in segment],
            thresholds.heatwave_max_gap_days,
        )
        run_start = 0
        while run_start < len(segment):
            if not merged_segment[run_start]:
                run_start += 1
                continue
            run_end = run_start
            while run_end < len(segment) and merged_segment[run_end]:
                run_end += 1
            run_indexes = segment[run_start:run_end]
            run_length = len(run_indexes)
            is_active_event = run_length >= thresholds.heatwave_min_duration_days
            event_start = dates[run_indexes[0]]
            for offset, global_index in enumerate(run_indexes, start=1):
                persistence_days[global_index] = offset
                if is_active_event:
                    event_active[global_index] = True
                    event_duration_days[global_index] = run_length
                    event_start_date[global_index] = event_start
                else:
                    candidate[global_index] = True
            run_start = run_end

    for index in range(size):
        reference_ready = reference_ready_for_detection[index]
        if not analysis_mask[index]:
            continue
        if not reference_ready:
            heatwave_status[index] = "insufficient_data"
            heatwave_category[index] = "insufficient_data"
            continue
        if event_active[index]:
            heatwave_status[index] = "active"
        elif candidate[index]:
            heatwave_status[index] = "candidate"
        heatwave_category[index] = _operational_category(
            normalized_intensity[index],
            event_active=event_active[index],
            reference_ready=reference_ready,
        )

    return OperationalSeries(
        climatology_mean=climatology_mean,
        threshold_sst=threshold_sst,
        threshold_anomaly=threshold_anomaly,
        anomaly_value=anomaly_value,
        intensity_above_threshold=intensity_above_threshold,
        normalized_intensity=normalized_intensity,
        event_active=event_active,
        candidate=candidate,
        event_duration_days=event_duration_days,
        event_start_date=event_start_date,
        heatwave_status=heatwave_status,
        heatwave_category=heatwave_category,
        persistence_days=persistence_days,
    )


def compute_mpa_timeseries(
    dataset: xr.Dataset,
    thresholds: ThresholdConfig,
    *,
    mpa_id: str,
    name: str,
    polygon: Polygon,
    anomaly_mode: str = "source",
    baseline_years: tuple[int, int] | None = None,
    time_range: tuple[str, str] | None = None,
) -> list[MPATimeseriesPoint]:
    del polygon
    if dataset.sizes.get("lat", 0) == 0 or dataset.sizes.get("lon", 0) == 0:
        raise NoDataInPolygonError(f"MPA '{mpa_id}' does not overlap the data grid.")

    polygon_cell_mask = np.any(np.isfinite(dataset["sst"].values), axis=0)
    if "sst_anomaly" in dataset:
        polygon_cell_mask |= np.any(np.isfinite(dataset["sst_anomaly"].values), axis=0)
    total_cells = int(np.count_nonzero(polygon_cell_mask))
    dates: list[date] = []
    mean_sst_values: list[float | None] = []
    max_sst_values: list[float | None] = []
    coverage_values: list[float] = []
    source_anomaly_values: list[float | None] = []
    for index in _iter_daily_indexes(dataset):
        sst_slice = dataset["sst"].isel(time=index).values
        valid_mask = np.isfinite(sst_slice)
        anomaly_slice = None
        if "sst_anomaly" in dataset:
            anomaly_slice = dataset["sst_anomaly"].isel(time=index).values
            valid_mask &= np.isfinite(anomaly_slice)
        valid_count = int(np.count_nonzero(valid_mask))
        coverage_fraction = valid_count / total_cells if total_cells > 0 else 0.0

        current_date = date.fromisoformat(str(dataset["time"].dt.date.values[index]))
        finite_sst_count = np.count_nonzero(np.isfinite(sst_slice))
        mean_sst = _safe_float(np.nanmean(sst_slice) if finite_sst_count else None)
        max_sst = _safe_float(np.nanmax(sst_slice) if finite_sst_count else None)
        source_anomaly = None
        if anomaly_slice is not None and valid_count:
            source_anomaly = _safe_float(np.nanmean(anomaly_slice))

        dates.append(current_date)
        mean_sst_values.append(mean_sst)
        max_sst_values.append(max_sst)
        coverage_values.append(coverage_fraction)
        source_anomaly_values.append(source_anomaly)

    output_mask = _output_mask(dates, time_range)
    rows: list[MPATimeseriesPoint] = []
    if thresholds.methodology == "operational_heatwave":
        operational = _compute_operational_series(
            dates,
            mean_sst_values,
            coverage_values,
            thresholds,
            baseline_years=baseline_years,
            time_range=time_range,
        )
        for index, include_row in enumerate(output_mask):
            if not include_row:
                continue
            reference_ready = bool(
                coverage_values[index] >= thresholds.minimum_coverage_fraction
                and mean_sst_values[index] is not None
                and operational.climatology_mean[index] is not None
                and operational.threshold_sst[index] is not None
            )
            alert_class = _operational_classify(
                heatwave_status=operational.heatwave_status[index],
                heatwave_category=operational.heatwave_category[index],
                coverage_fraction=coverage_values[index],
                reference_ready=reference_ready,
                thresholds=thresholds,
            )
            rows.append(
                MPATimeseriesPoint(
                    mpa_id=mpa_id,
                    name=name,
                    date=dates[index],
                    mean_sst=mean_sst_values[index],
                    max_sst=max_sst_values[index],
                    anomaly_value=operational.anomaly_value[index],
                    persistence_days=operational.persistence_days[index],
                    alert_class=alert_class,
                    coverage_fraction=coverage_values[index],
                    confidence_note=_confidence_note(
                        coverage_values[index],
                        alert_class,
                        methodology=thresholds.methodology,
                        heatwave_status=operational.heatwave_status[index],
                        heatwave_category=operational.heatwave_category[index],
                    ),
                    climatology_mean=operational.climatology_mean[index],
                    threshold_sst=operational.threshold_sst[index],
                    threshold_anomaly=operational.threshold_anomaly[index],
                    intensity_above_threshold=operational.intensity_above_threshold[index],
                    normalized_intensity=operational.normalized_intensity[index],
                    heatwave_status=operational.heatwave_status[index],
                    heatwave_category=operational.heatwave_category[index],
                    event_duration_days=operational.event_duration_days[index],
                    event_start_date=operational.event_start_date[index],
                )
            )
        return rows

    if anomaly_mode == "daily_climatology" and "sst_anomaly" not in dataset:
        anomaly_values = _compute_daily_climatology_anomalies(
            dates,
            mean_sst_values,
            baseline_years=baseline_years,
            time_range=time_range,
        )
    else:
        anomaly_values = source_anomaly_values

    persistence_days = 0
    previous_date: date | None = None
    for current_date, mean_sst, max_sst, anomaly_value, coverage_fraction, include_row in zip(
        dates,
        mean_sst_values,
        max_sst_values,
        anomaly_values,
        coverage_values,
        output_mask,
        strict=True,
    ):
        if anomaly_value is not None and anomaly_value >= thresholds.watch_anomaly:
            if previous_date is not None and current_date == previous_date + timedelta(days=1):
                persistence_days += 1
            else:
                persistence_days = 1
        else:
            persistence_days = 0
        alert_class = _screening_classify(
            anomaly_value,
            persistence_days,
            coverage_fraction,
            thresholds,
        )
        if include_row:
            rows.append(
                MPATimeseriesPoint(
                    mpa_id=mpa_id,
                    name=name,
                    date=current_date,
                    mean_sst=mean_sst,
                    max_sst=max_sst,
                    anomaly_value=anomaly_value,
                    persistence_days=persistence_days,
                    alert_class=alert_class,
                    coverage_fraction=coverage_fraction,
                    confidence_note=_confidence_note(
                        coverage_fraction,
                        alert_class,
                        methodology=thresholds.methodology,
                    ),
                    heatwave_status="insufficient_data"
                    if alert_class == "insufficient_data"
                    else "none",
                    heatwave_category="insufficient_data"
                    if alert_class == "insufficient_data"
                    else "none",
                )
            )
        previous_date = current_date
    return rows
