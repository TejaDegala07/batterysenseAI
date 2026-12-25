from __future__ import annotations

import pandas as pd

from batterysense.preprocessing.pipeline import clean_and_engineer, write_phase2_exports


def make_raw(sample_count: int = 5):
    timestamps = pd.date_range("2026-01-01T00:00:00Z", periods=sample_count, freq="30s")
    soc_values = [100.0, 90.0, 80.0, 5.0, 0.0][:sample_count]
    ids = [f"sample-{index}" for index in range(sample_count)]
    battery = pd.DataFrame(
        {
            "id": range(1, sample_count + 1),
            "sample_id": ids,
            "recorded_at": timestamps.astype(str),
            "percent": soc_values,
            "plugged": [0] * sample_count,
            "seconds_left": [None] * sample_count,
            "design_capacity_mwh": [50000] * sample_count,
            "full_charge_capacity_mwh": [40000] * sample_count,
            "health_percent": [80.0] * sample_count,
            "cycle_count": [10] * sample_count,
            "rate_mw": [None] * sample_count,
        }
    )
    system = pd.DataFrame(
        {
            "id": range(1, sample_count + 1),
            "sample_id": ids,
            "recorded_at": (timestamps + pd.Timedelta(seconds=1)).astype(str),
            "static_recorded_at": [timestamps[0].isoformat()] * sample_count,
            "cpu_percent": [10.0, 20.0, None, 25.0, 30.0][:sample_count],
            "memory_percent": [40.0] * sample_count,
            "gpu_percent": [None] * sample_count,
            "screen_brightness_percent": [50] * sample_count,
        }
    )
    processes = pd.DataFrame(
        {
            "id": range(1, sample_count + 1),
            "sample_id": ids,
            "recorded_at": timestamps.astype(str),
            "pid": [100] * sample_count,
            "name": ["test-process"] * sample_count,
            "cpu_percent": [2.0] * sample_count,
            "memory_percent": [1.0] * sample_count,
            "memory_rss_bytes": [1000] * sample_count,
            "has_visible_window": [0] * sample_count,
        }
    )
    return {
        "battery_readings": battery,
        "system_readings": system,
        "application_usage": processes,
        "startup_applications": pd.DataFrame(),
    }


def test_health_calculation_units_and_runtime_session_target():
    result = clean_and_engineer(make_raw())

    assert result.batteries["health_percent_calculated"].tolist() == [80.0] * 5
    assert result.batteries["capacity_degradation_percent"].tolist() == [20.0] * 5
    assert result.quality["runtime_labels_ready"] is True
    assert result.merged["remaining_discharge_seconds_observed"].tolist() == [90.0, 60.0, 30.0, 0.0, 0.0]
    assert result.merged["discharge_rate_percent_per_hour"].isna().iloc[0]
    assert result.merged["discharge_rate_percent_per_hour"].iloc[1] == 1200.0
    assert result.merged["background_process_count"].tolist() == [1] * 5
    assert "app_power_note" in result.quality


def test_missing_hardware_data_does_not_break_processing():
    raw = make_raw()
    raw["system_readings"] = raw["system_readings"].drop(
        columns=["gpu_percent", "screen_brightness_percent"]
    )

    result = clean_and_engineer(raw)

    assert len(result.merged) == 5
    assert result.quality["quality_flags"]["gpu_not_observed_by_current_collector"] is True


def test_gpu_value_without_provider_provenance_is_audit_only():
    raw = make_raw(1)
    raw["system_readings"].loc[0, "gpu_percent"] = 11.0

    result = clean_and_engineer(raw)

    assert pd.isna(result.systems.loc[0, "gpu_percent"])
    assert result.systems.loc[0, "gpu_percent_raw_unverified"] == 11.0
    assert result.quality["quality_flags"]["gpu_provenance_missing"] is True


def test_invalid_values_are_flagged_and_rows_preserved():
    raw = make_raw()
    raw["battery_readings"].loc[0, "percent"] = 150.0
    raw["system_readings"].loc[1, "cpu_percent"] = -5.0

    result = clean_and_engineer(raw)

    assert len(result.batteries) == 5
    assert len(result.systems) == 5
    assert pd.isna(result.batteries.loc[0, "percent"])
    assert result.batteries.loc[0, "percent_raw_invalid"] == 150.0
    assert result.quality["battery_percent_invalid_values"] == 1
    assert result.quality["system_cpu_percent_invalid_values"] == 1


def test_duplicate_samples_keep_latest_known_sample_row():
    raw = make_raw(2)
    duplicate = raw["battery_readings"].iloc[[0]].copy()
    duplicate["id"] = 99
    duplicate["percent"] = 95.0
    raw["battery_readings"] = pd.concat([raw["battery_readings"], duplicate], ignore_index=True)

    result = clean_and_engineer(raw)

    assert len(result.batteries) == 2
    assert result.quality["battery_duplicates_removed"] == 1
    assert result.batteries.loc[result.batteries["sample_id"] == "sample-0", "percent"].iloc[0] == 95.0


def test_process_rolling_features_reset_when_pid_is_reused():
    raw = make_raw(4)
    raw["application_usage"]["cpu_percent"] = [10.0, 20.0, 90.0, 100.0]
    raw["application_usage"]["process_created_at"] = [
        "2025-12-01T00:00:00+00:00",
        "2025-12-01T00:00:00+00:00",
        "2025-12-02T00:00:00+00:00",
        "2025-12-02T00:00:00+00:00",
    ]

    result = clean_and_engineer(raw, rolling_window=2)

    assert result.processes["cpu_percent_rolling_mean"].tolist() == [10.0, 15.0, 90.0, 95.0]


def test_sample_ids_pair_tables_and_legacy_rows_are_not_falsely_joined():
    raw = make_raw(2)
    raw["battery_readings"].loc[0, "sample_id"] = None
    raw["system_readings"].loc[0, "sample_id"] = None

    result = clean_and_engineer(raw)

    assert result.quality["matched_battery_system_rows"] == 1
    assert result.quality["legacy_rows_without_sample_id"]["battery"] == 1
    assert result.quality["legacy_rows_without_sample_id"]["system"] == 1


def test_incomplete_discharge_does_not_generate_observed_target_but_supports_partial_estimate():
    raw = make_raw(3)  # 100%, 90%, 80% over 60 seconds (drop = 20%)

    result = clean_and_engineer(raw, endpoint_percent=5.0, min_partial_soc_drop_percent=5.0)

    assert result.quality["runtime_labels_ready"] is False
    assert result.merged["remaining_discharge_seconds_observed"].isna().all()
    assert result.quality["partial_runtime_estimates_ready"] is True
    assert (result.merged["runtime_target_type"] == "partial_session_estimate").all()
    assert result.merged["remaining_discharge_seconds_partial_est"].notna().all()


def test_configurable_discharge_endpoint_marks_session_observed():
    import pytest

    raw = make_raw(3)
    raw["battery_readings"]["percent"] = [40.0, 30.0, 20.0]

    result = clean_and_engineer(raw, endpoint_percent=20.0)

    assert result.quality["runtime_labels_ready"] is True
    assert (result.merged["runtime_target_type"] == "observed").all()
    assert result.merged["remaining_discharge_seconds_observed"].tolist() == [60.0, 30.0, 0.0]

    with pytest.raises(ValueError, match="between 0 and 50"):
        clean_and_engineer(raw, endpoint_percent=80.0)


def test_export_creates_separate_candidate_files_and_quality_report(tmp_path):
    result = clean_and_engineer(make_raw())

    paths = write_phase2_exports(result, tmp_path)

    assert "runtime_prediction_candidates.csv" in paths
    assert "degradation_candidates.csv" in paths
    assert "dataset_quality_report.json" in paths
    assert pd.read_csv(paths["runtime_prediction_candidates.csv"]).shape[0] == 5
    assert pd.read_csv(paths["drain_anomaly_candidates.csv"]).shape[0] == 5
