"""Deterministic, leakage-conscious preprocessing and feature engineering for local telemetry."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from batterysense.database.repository import SQLiteRepository


@dataclass(slots=True)
class PipelineResult:
    batteries: pd.DataFrame
    systems: pd.DataFrame
    processes: pd.DataFrame
    startups: pd.DataFrame
    merged: pd.DataFrame
    quality: dict[str, Any]


def _read_table(path: Path, table: str) -> pd.DataFrame:
    import sqlite3

    if not path.exists():
        return pd.DataFrame()
    connection = sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True)
    try:
        present = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
        ).fetchone()
        if present is None:
            return pd.DataFrame()
        return pd.read_sql_query(f"SELECT * FROM {table}", connection)
    finally:
        connection.close()


def read_local_telemetry(database_path: Path | str) -> dict[str, pd.DataFrame]:
    """Load telemetry without mutating the source SQLite database."""
    path = Path(database_path).expanduser()
    result = {}
    for table in ("battery_readings", "system_readings", "application_usage", "startup_applications"):
        result[table] = _read_table(path, table)
    return result


def _normalize_timestamp(frame: pd.DataFrame, column: str, report: dict[str, Any]) -> pd.DataFrame:
    if column not in frame.columns:
        frame[column] = pd.Series(dtype="datetime64[ns, UTC]")
        return frame
    original = frame[column]
    parsed = pd.to_datetime(original, errors="coerce", utc=True)
    missing = original.isna() | original.astype("string").str.strip().eq("")
    invalid = int((parsed.isna() & ~missing).sum())
    report[f"{column}_invalid_timestamp_rows"] = invalid
    report[f"{column}_missing_timestamp_rows"] = int(missing.sum())
    frame[column] = parsed
    return frame


def _deduplicate(frame: pd.DataFrame, keys: list[str], report: dict[str, Any], label: str) -> pd.DataFrame:
    if frame.empty or not all(key in frame.columns for key in keys):
        report[f"{label}_duplicates_removed"] = 0
        return frame
    duplicate_mask = pd.Series(False, index=frame.index)
    key_frame = frame[keys]
    known_key = key_frame.notna().all(axis=1)
    duplicate_mask.loc[known_key] = key_frame.loc[known_key].duplicated(keep="last")
    # Legacy rows without provenance are deduplicated only when the full payload matches.
    unknown_rows = frame.loc[~known_key].drop(columns=["id"], errors="ignore")
    duplicate_mask.loc[~known_key] = unknown_rows.duplicated(keep="last")
    removed = int(duplicate_mask.sum())
    report[f"{label}_duplicates_removed"] = removed
    return frame.loc[~duplicate_mask].copy()


def _set_invalid_to_na(
    frame: pd.DataFrame,
    ranges: dict[str, tuple[float | None, float | None]],
    report: dict[str, Any],
    label: str,
) -> pd.DataFrame:
    frame = frame.copy()
    for column, (minimum, maximum) in ranges.items():
        if column not in frame.columns:
            continue
        values = pd.to_numeric(frame[column], errors="coerce")
        invalid = pd.Series(False, index=frame.index)
        if minimum is not None:
            invalid |= values < minimum
        if maximum is not None:
            invalid |= values > maximum
        # Impossible values are nulled but the source row is retained for audit.
        report[f"{label}_{column}_invalid_values"] = int(invalid.sum())
        if invalid.any():
            frame[f"{column}_raw_invalid"] = values.where(invalid)
        frame[column] = values.mask(invalid)
    return frame


def clean_and_engineer(
    raw: dict[str, pd.DataFrame],
    *,
    max_join_gap_seconds: float = 10.0,
    session_gap_seconds: float = 120.0,
    rolling_window: int = 5,
    endpoint_percent: float = 5.0,
    min_partial_soc_drop_percent: float = 5.0,
) -> PipelineResult:
    """Normalize legacy/new schemas, pair samples, preserve anomalies, and derive supported features."""
    if not 0.0 <= endpoint_percent <= 50.0:
        raise ValueError("endpoint_percent must be between 0 and 50")
    if min_partial_soc_drop_percent < 1.0:
        raise ValueError("min_partial_soc_drop_percent must be at least 1.0")
    report: dict[str, Any] = {
        "source_row_counts": {name: int(frame.shape[0]) for name, frame in raw.items()},
        "legacy_rows_without_sample_id": {},
        "historical_degradation_ready": False,
        "runtime_labels_ready": False,
        "partial_runtime_estimates_ready": False,
        "runtime_endpoint_percent": float(endpoint_percent),
        "min_partial_soc_drop_percent": float(min_partial_soc_drop_percent),
        "anomaly_rows_preserved": True,
    }

    batteries = raw.get("battery_readings", pd.DataFrame()).copy()
    systems = raw.get("system_readings", pd.DataFrame()).copy()
    processes = raw.get("application_usage", pd.DataFrame()).copy()
    startups = raw.get("startup_applications", pd.DataFrame()).copy()

    for frame_name, frame in (("battery", batteries), ("system", systems), ("process", processes)):
        if "sample_id" not in frame.columns:
            frame["sample_id"] = pd.NA
        report["legacy_rows_without_sample_id"][frame_name] = int(frame["sample_id"].isna().sum())

    if "gpu_source" not in systems:
        systems["gpu_source"] = pd.NA
    if "gpu_percent" in systems:
        gpu_values = pd.to_numeric(systems["gpu_percent"], errors="coerce")
        unverified_gpu = gpu_values.notna() & systems["gpu_source"].isna()
        report["gpu_values_without_provenance"] = int(unverified_gpu.sum())
        if unverified_gpu.any():
            systems["gpu_percent_raw_unverified"] = gpu_values.where(unverified_gpu)
            systems.loc[unverified_gpu, "gpu_percent"] = pd.NA
    else:
        report["gpu_values_without_provenance"] = 0

    batteries = _normalize_timestamp(batteries, "recorded_at", report)
    systems = _normalize_timestamp(systems, "recorded_at", report)
    processes = _normalize_timestamp(processes, "recorded_at", report)
    if "process_created_at" in processes.columns:
        processes = _normalize_timestamp(processes, "process_created_at", report)
    else:
        processes["process_created_at"] = pd.NaT
        report["process_created_at_invalid_timestamp_rows"] = 0
        report["process_created_at_missing_timestamp_rows"] = len(processes)
    startups = _normalize_timestamp(startups, "seen_at", report)
    if "static_recorded_at" in systems.columns:
        systems = _normalize_timestamp(systems, "static_recorded_at", report)
    else:
        systems["static_recorded_at"] = pd.NaT
        systems["static_recorded_at_quality"] = "legacy_unknown"

    batteries = _deduplicate(batteries, ["sample_id", "recorded_at"], report, "battery")
    systems = _deduplicate(systems, ["sample_id", "recorded_at"], report, "system")
    processes = _deduplicate(processes, ["sample_id", "recorded_at", "pid"], report, "process")
    startups = _deduplicate(startups, ["seen_at", "name", "source"], report, "startup")
    batteries = batteries.sort_values("recorded_at", kind="stable").reset_index(drop=True)
    systems = systems.sort_values("recorded_at", kind="stable").reset_index(drop=True)
    processes = processes.sort_values("recorded_at", kind="stable").reset_index(drop=True)
    startups = startups.sort_values("seen_at", kind="stable").reset_index(drop=True)

    batteries = _set_invalid_to_na(
        batteries,
        {
            "percent": (0, 100),
            "plugged": (0, 1),
            "health_percent": (0, 200),
            "seconds_left": (0, None),
            "design_capacity_mwh": (1, None),
            "full_charge_capacity_mwh": (1, None),
            "cycle_count": (0, None),
            "voltage_mv": (1, None),
        },
        report,
        "battery",
    )
    if "plugged" in batteries:
        batteries["plugged"] = batteries["plugged"].map(
            {0: False, 1: True, False: False, True: True}
        ).astype("boolean")
    systems = _set_invalid_to_na(
        systems,
        {
            "cpu_percent": (0, 100),
            "memory_percent": (0, 100),
            "gpu_percent": (0, 100),
            "screen_brightness_percent": (0, 100),
            "memory_used_bytes": (0, None),
            "memory_total_bytes": (1, None),
            "uptime_seconds": (0, None),
        },
        report,
        "system",
    )
    processes = _set_invalid_to_na(
        processes,
        {
            "cpu_percent": (0, 100),
            "memory_percent": (0, 100),
            "memory_rss_bytes": (0, None),
        },
        report,
        "process",
    )

    if "health_percent" not in batteries:
        batteries["health_percent"] = pd.NA
    if "full_charge_capacity_mwh" in batteries and "design_capacity_mwh" in batteries:
        calculated_health = (
            pd.to_numeric(batteries["full_charge_capacity_mwh"], errors="coerce")
            / pd.to_numeric(batteries["design_capacity_mwh"], errors="coerce")
            * 100.0
        )
        valid_health = calculated_health.between(0, 200)
        batteries["health_percent_calculated"] = calculated_health.where(valid_health)
        existing = pd.to_numeric(batteries["health_percent"], errors="coerce")
        batteries["health_percent_mismatch"] = (
            existing.notna()
            & batteries["health_percent_calculated"].notna()
            & ((existing - batteries["health_percent_calculated"]).abs() > 0.5)
        )
        report["battery_health_formula"] = "100 * full_charge_capacity_mwh / design_capacity_mwh"
    else:
        batteries["health_percent_calculated"] = pd.NA
        batteries["health_percent_mismatch"] = False
    batteries["capacity_degradation_percent"] = 100.0 - pd.to_numeric(
        batteries["health_percent_calculated"], errors="coerce"
    )

    if "sample_id" in batteries and "sample_id" in systems:
        merge_keys = ["sample_id"]
        batteries_with_id = batteries.dropna(subset=["sample_id"])
        systems_with_id = systems.dropna(subset=["sample_id"])
        merged = batteries_with_id.merge(
            systems_with_id, on="sample_id", how="inner", suffixes=("_battery", "_system")
        )
        merged["join_method"] = "sample_id"
    else:
        merged = batteries.iloc[0:0].copy()
        merge_keys = []
    if not merged.empty and "recorded_at_battery" in merged and "recorded_at_system" in merged:
        merged["sample_time_gap_seconds"] = (
            merged["recorded_at_battery"] - merged["recorded_at_system"]
        ).abs().dt.total_seconds()
        outside = merged["sample_time_gap_seconds"] > max_join_gap_seconds
        merged.loc[outside, [column for column in systems.columns if column in merged.columns]] = pd.NA
        merged.loc[outside, "join_method"] = "sample_id_time_gap_exceeded"
    report["matched_battery_system_rows"] = int(len(merged))
    report["merged_rows_without_provenance"] = int(merged.get("sample_id", pd.Series(dtype=object)).isna().sum())

    # A degradation label needs repeated capacity observations on the same device.
    if "health_percent_calculated" in batteries and batteries["health_percent_calculated"].notna().sum() >= 2:
        report["historical_degradation_ready"] = batteries["health_percent_calculated"].dropna().nunique() >= 2
    report["runtime_labels_ready"] = False
    report["runtime_label_reason"] = (
        "The collected OS remaining-time estimate is not a ground-truth discharge-session endpoint; "
        "a complete uninterrupted discharge from sampled start to shutdown/low-charge event is required."
    )

    if not processes.empty and "cpu_percent" in processes:
        process_created = processes["process_created_at"].astype("string")
        legacy_name = processes.get("name", pd.Series(pd.NA, index=processes.index)).astype("string")
        process_started_key = process_created.where(process_created.notna(), "legacy:" + legacy_name.fillna("unknown"))
        processes["_process_instance_key"] = processes["pid"].astype("string") + "@" + process_started_key
        report["process_rows_without_start_provenance"] = int(processes["process_created_at"].isna().sum())
        processes = processes.sort_values(["_process_instance_key", "recorded_at"], kind="stable")
        processes["cpu_percent_rolling_mean"] = processes.groupby("_process_instance_key", dropna=False)["cpu_percent"].transform(
            lambda values: values.rolling(rolling_window, min_periods=1).mean()
        )
        if "memory_percent" in processes:
            processes["memory_percent_rolling_mean"] = processes.groupby("_process_instance_key", dropna=False)["memory_percent"].transform(
                lambda values: values.rolling(rolling_window, min_periods=1).mean()
            )
        if "name" in processes:
            processes["is_background_process"] = processes["has_visible_window"].eq(0)
        processes = processes.drop(columns=["_process_instance_key"])

    if not merged.empty and "percent" in merged:
        time_col = "recorded_at_battery" if "recorded_at_battery" in merged else "recorded_at"
        plug_col = "plugged"
        if plug_col in merged:
            merged = merged.sort_values(time_col, kind="stable").reset_index(drop=True)
            sample_time = merged[time_col]
            elapsed = sample_time.diff().dt.total_seconds()
            state = merged[plug_col]
            previous_state = state.shift()
            max_gap = session_gap_seconds
            boundary = state.isna() | previous_state.isna() | state.ne(previous_state) | elapsed.isna() | (elapsed <= 0) | (elapsed > max_gap)
            merged["session_id"] = boundary.cumsum().astype("int64")
            merged["session_state"] = state.map({True: "charging", False: "discharging"})
            percent = pd.to_numeric(merged["percent"], errors="coerce")
            previous_percent = percent.shift()
            valid_discharge_step = (
                state.eq(False)
                & previous_state.eq(False)
                & ~boundary
                & percent.notna()
                & previous_percent.notna()
                & percent.le(previous_percent)
                & elapsed.gt(0)
            )
            merged["discharge_rate_percent_per_hour"] = pd.NA
            merged.loc[valid_discharge_step, "discharge_rate_percent_per_hour"] = (
                (previous_percent[valid_discharge_step] - percent[valid_discharge_step])
                / (elapsed[valid_discharge_step] / 3600.0)
            )
            merged["session_elapsed_seconds"] = merged.groupby("session_id")[time_col].transform(
                lambda values: (values - values.min()).dt.total_seconds()
            )
            session_sizes = merged.groupby("session_id")[time_col].transform("count")
            merged["session_duration_seconds"] = merged.groupby("session_id")[time_col].transform(
                lambda values: (values.max() - values.min()).total_seconds()
            ).where(session_sizes >= 2)
            # Observed labels require a continuous discharge session reaching <= endpoint_percent.
            # Partial sessions with sufficient duration and SOC drop produce a separate estimate column.
            merged["remaining_discharge_seconds_observed"] = pd.NA
            merged["remaining_discharge_seconds_partial_est"] = pd.NA
            merged["runtime_target_type"] = pd.NA
            discharge_rows = merged["session_state"].eq("discharging") & percent.notna()
            for _, indexes in merged.loc[discharge_rows].groupby("session_id").groups.items():
                session = merged.loc[indexes]
                if session[time_col].isna().any() or len(session) < 2:
                    continue
                start_time = session[time_col].min()
                endpoint = session.loc[percent.loc[indexes].le(endpoint_percent)]
                if not endpoint.empty:
                    end_time = endpoint[time_col].iloc[0]
                    if (end_time - start_time).total_seconds() < 60:
                        continue
                    merged.loc[indexes, "remaining_discharge_seconds_observed"] = (
                        end_time - merged.loc[indexes, time_col]
                    ).dt.total_seconds().clip(lower=0)
                    merged.loc[indexes, "runtime_target_type"] = "observed"
                    continue

                # Partial discharge estimate (distinct from observed ground truth).
                last_time = session[time_col].max()
                duration_s = (last_time - start_time).total_seconds()
                if duration_s < 60:
                    continue
                soc_start = float(percent.loc[indexes].iloc[0])
                soc_end = float(percent.loc[indexes].iloc[-1])
                soc_drop = soc_start - soc_end
                if soc_drop < min_partial_soc_drop_percent:
                    continue
                avg_rate_per_sec = soc_drop / duration_s
                if avg_rate_per_sec <= 0:
                    continue
                merged.loc[indexes, "remaining_discharge_seconds_partial_est"] = (
                    (percent.loc[indexes] - endpoint_percent).clip(lower=0) / avg_rate_per_sec
                )
                merged.loc[indexes, "runtime_target_type"] = "partial_session_estimate"

            observed_count = int(merged["remaining_discharge_seconds_observed"].notna().sum())
            partial_count = int(merged["remaining_discharge_seconds_partial_est"].notna().sum())
            report["runtime_labels_ready"] = bool(observed_count >= 2)
            report["partial_runtime_estimates_ready"] = bool(partial_count >= 2)
            report["observed_runtime_rows"] = observed_count
            report["partial_runtime_estimate_rows"] = partial_count
            if report["runtime_labels_ready"]:
                report["runtime_label_reason"] = (
                    f"Observed duration to <= {endpoint_percent:g}% SOC within a contiguous discharge session."
                )
                report["runtime_target"] = "remaining_discharge_seconds_observed"
            elif report["partial_runtime_estimates_ready"]:
                report["runtime_label_reason"] = (
                    f"No continuous discharge session reached <= {endpoint_percent:g}% SOC yet; "
                    f"{partial_count} partial-session estimated rows are available separately "
                    "('remaining_discharge_seconds_partial_est')."
                )
            else:
                report["runtime_label_reason"] = (
                    f"No continuous discharge session with at least two samples ending at <= {endpoint_percent:g}% SOC "
                    "or dropping sufficiently for a partial-session estimate."
                )

    if not merged.empty:
        merged = merged.sort_values("recorded_at_battery" if "recorded_at_battery" in merged else "recorded_at", kind="stable")
        for column in ("cpu_percent", "memory_percent"):
            system_column = f"{column}_system" if f"{column}_system" in merged else column
            if system_column in merged:
                merged[f"{column}_rolling_mean"] = pd.to_numeric(merged[system_column], errors="coerce").rolling(
                    rolling_window, min_periods=1
                ).mean()
        if "sample_id" in processes and processes["sample_id"].notna().any():
            aggregate_fields: dict[str, tuple[str, str]] = {}
            if "cpu_percent" in processes:
                aggregate_fields["process_cpu_percent_sum"] = ("cpu_percent", "sum")
            if "memory_percent" in processes:
                aggregate_fields["process_memory_percent_mean"] = ("memory_percent", "mean")
            if "pid" in processes:
                aggregate_fields["process_count"] = ("pid", "count")
            if "is_background_process" in processes:
                aggregate_fields["background_process_count"] = ("is_background_process", "sum")
            if aggregate_fields:
                aggregation = {
                    feature: pd.NamedAgg(column=column, aggfunc=method)
                    for feature, (column, method) in aggregate_fields.items()
                }
                per_sample = processes.dropna(subset=["sample_id"]).groupby("sample_id", as_index=False).agg(**aggregation)
                merged = merged.merge(per_sample, on="sample_id", how="left")

    for frame_name, frame in (("battery", batteries), ("system", systems), ("process", processes), ("startup", startups), ("merged", merged)):
        report[f"{frame_name}_row_counts_cleaned"] = int(len(frame))
        report[f"{frame_name}_missing_fraction"] = {
            column: round(float(frame[column].isna().mean()), 6)
            for column in frame.columns
            if len(frame)
        }
    report["session_feature_note"] = "Sessions require known plugged state and samples separated by no more than session_gap_seconds."
    report["app_power_note"] = "Per-process CPU/memory describe activity only and are not power or energy measurements."
    report["feature_definitions"] = {
        "health_percent_calculated": "100 * full_charge_capacity_mwh / design_capacity_mwh; nullable if either capacity is absent/invalid.",
        "capacity_degradation_percent": "100 - calculated health_percent; descriptive proxy, not a degradation rate.",
        "discharge_rate_percent_per_hour": "Positive SOC percentage-points lost per hour between consecutive valid samples in a contiguous unplugged session.",
        "cpu_percent_rolling_mean": "Trailing rolling average of process CPU percent by PID; warm-up/missing values remain null.",
        "memory_percent_rolling_mean": "Trailing rolling average of process memory percentage by PID.",
        "session_duration_seconds": "Observed elapsed duration within a continuous charge-state segment; only calculated from at least two samples.",
        "remaining_discharge_seconds_observed": "Future-derived label to first observed <=5% SOC endpoint in a continuous discharge segment; never a feature.",
        "process_cpu_percent_sum": "Sum of process CPU activity percentages per sample; may exceed 100 across cores and is not power.",
        "process_memory_percent_mean": "Mean memory share across observed process snapshot; not power.",
        "background_process_count": "Count of processes without a visible top-level window when Windows classification is available.",
    }
    report["recommended_split"] = "Time-based split by complete session; if multiple devices are added, group by device before temporal split. Never random-split rows from the same session."
    report["quality_flags"] = {
        "source_provenance_missing": any(count > 0 for count in report["legacy_rows_without_sample_id"].values()),
        "few_battery_samples": len(batteries) < 100,
        "no_complete_discharge_sessions": True,
        "gpu_not_observed_by_current_collector": "gpu_percent" not in systems or systems["gpu_percent"].notna().sum() == 0,
        "gpu_provenance_missing": report["gpu_values_without_provenance"] > 0,
    }
    return PipelineResult(batteries, systems, processes, startups, merged, report)


def load_and_process(database_path: Path | str, **kwargs: Any) -> PipelineResult:
    return clean_and_engineer(read_local_telemetry(database_path), **kwargs)


def write_phase2_exports(result: PipelineResult, output_dir: Path | str) -> dict[str, Path]:
    """Write local, privacy-minimized CSVs and a JSON quality report."""
    import json

    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    runtime = result.merged.iloc[0:0].copy()
    has_obs = "remaining_discharge_seconds_observed" in result.merged
    has_part = "remaining_discharge_seconds_partial_est" in result.merged
    if has_obs or has_part:
        mask = pd.Series(False, index=result.merged.index)
        if has_obs:
            mask |= result.merged["remaining_discharge_seconds_observed"].notna()
        if has_part:
            mask |= result.merged["remaining_discharge_seconds_partial_est"].notna()
        runtime = result.merged.loc[mask].copy()
    runtime_features = [
        "percent", "plugged", "cpu_percent", "memory_percent", "gpu_percent",
        "thermal_zone_celsius", "screen_brightness_percent", "power_mode", "uptime_seconds",
        "cpu_percent_rolling_mean", "memory_percent_rolling_mean",
        "process_cpu_percent_sum", "process_memory_percent_mean", "process_count",
        "background_process_count", "discharge_rate_percent_per_hour",
    ]
    runtime_metadata = ["sample_id", "recorded_at_battery", "session_id", "runtime_target_type"]
    runtime_columns = runtime_metadata + runtime_features + [
        "remaining_discharge_seconds_observed",
        "remaining_discharge_seconds_partial_est",
    ]
    runtime = runtime.reindex(columns=runtime_columns)
    degradation = result.batteries.iloc[0:0].copy()
    degradation_features = ["cycle_count", "recorded_at", "design_capacity_mwh", "full_charge_capacity_mwh"]
    degradation_columns = degradation_features + ["health_percent_calculated"]
    if result.quality.get("historical_degradation_ready"):
        degradation = result.batteries.loc[
            result.batteries["health_percent_calculated"].notna()
        ].copy()
    degradation = degradation.reindex(columns=degradation_columns)
    anomaly = result.batteries.rename(columns={"recorded_at": "recorded_at_battery"}).copy()
    if "sample_id" in anomaly and "sample_id" in result.systems:
        verified_systems = result.systems.dropna(subset=["sample_id"]).rename(
            columns={"recorded_at": "recorded_at_system", "id": "system_id"}
        )
        anomaly = anomaly.merge(
            verified_systems,
            on="sample_id",
            how="left",
        )
    anomaly_features = [
        "sample_id", "recorded_at_battery", "recorded_at_system", "percent", "plugged", "health_percent_calculated",
        "capacity_degradation_percent", "design_capacity_mwh", "full_charge_capacity_mwh",
        "cycle_count", "rate_mw", "percent_raw_invalid", "health_percent_raw_invalid",
        "cpu_percent", "memory_percent", "gpu_percent", "gpu_source",
        "gpu_percent_raw_unverified", "thermal_zone_celsius", "screen_brightness_percent",
        "power_mode", "process_cpu_percent_sum", "process_memory_percent_mean", "process_count",
        "background_process_count",
    ]
    anomaly = anomaly.reindex(columns=anomaly_features).copy()
    recommendation_features = [
        "sample_id", "recorded_at_battery", "percent", "plugged", "health_percent_calculated",
        "cpu_percent", "memory_percent", "screen_brightness_percent", "power_mode",
        "process_cpu_percent_sum", "process_memory_percent_mean", "background_process_count",
    ]
    recommendation_analysis = result.merged.reindex(columns=recommendation_features).copy()
    frames = {
        "battery_cleaned.csv": result.batteries,
        "system_cleaned.csv": result.systems,
        "process_activity_cleaned.csv": result.processes,
        "startup_inventory_cleaned.csv": result.startups,
        "runtime_prediction_candidates.csv": runtime,
        "degradation_candidates.csv": degradation,
        "drain_anomaly_candidates.csv": anomaly,
        "recommendation_analysis_candidates.csv": recommendation_analysis,
    }
    # Drop identifying process commands from the analysis export; retain coarse names/PID only locally.
    if "command" in frames["startup_inventory_cleaned.csv"]:
        frames["startup_inventory_cleaned.csv"] = frames["startup_inventory_cleaned.csv"].drop(columns=["command"])
    paths: dict[str, Path] = {}
    for name, frame in frames.items():
        target = output / name
        frame.to_csv(target, index=False)
        paths[name] = target
    result.quality["candidate_datasets"] = {
        "runtime_prediction_candidates.csv": {
            "rows": len(runtime),
            "features": [column for column in runtime_features if column in runtime.columns],
            "target": "remaining_discharge_seconds_observed",
            "target_rows": int(runtime["remaining_discharge_seconds_observed"].notna().sum())
            if "remaining_discharge_seconds_observed" in runtime else 0,
            "split": "chronological by complete session; never random-split adjacent samples",
        },
        "degradation_candidates.csv": {
            "rows": len(degradation),
            "features": [column for column in degradation.columns if column != "health_percent_calculated"],
            "target": "health_percent_calculated",
            "target_rows": int(degradation["health_percent_calculated"].notna().sum())
            if "health_percent_calculated" in degradation else 0,
            "split": "time-based; group by device if more devices are collected",
        },
        "drain_anomaly_candidates.csv": {
            "rows": len(anomaly),
            "features": list(anomaly.columns),
            "target": None,
            "note": "One row per genuine battery observation; system context appears only when shared non-null sample_id exists. Raw abnormal readings are retained in *_raw_invalid audit columns; CPU/RAM are not power.",
        },
        "recommendation_analysis_candidates.csv": {
            "rows": len(recommendation_analysis),
            "features": list(recommendation_analysis.columns),
            "target": None,
            "note": "Descriptive candidate data only; no recommendation effects or causal claims.",
        },
    }
    report_path = output / "dataset_quality_report.json"
    report_path.write_text(json.dumps(result.quality, indent=2, default=str), encoding="utf-8")
    paths[report_path.name] = report_path
    return paths
