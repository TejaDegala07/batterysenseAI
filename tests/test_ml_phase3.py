from __future__ import annotations

import json

import numpy as np
import pandas as pd

from batterysense.ml.anomaly import detect_drain_anomaly, train_anomaly_detector
from batterysense.ml.applications import analyze_applications, analyze_startup_applications
from batterysense.ml.explainability import explain_runtime_prediction
from batterysense.ml.health import analyze_battery_health, compute_current_health
from batterysense.ml.runtime import predict_runtime, train_runtime_models
from batterysense.ml.schemas import format_duration_hours_minutes
from batterysense.ml.service import BatterySenseMLService
from batterysense.ml.splits import split_chronologically, split_sessions_chronologically
from batterysense.models import (
    BatteryReading,
    MonitorSnapshot,
    ProcessReading,
    StartupApplication,
    SystemReading,
)
from batterysense.preprocessing.pipeline import PipelineResult


def _make_runtime_frame(n_sessions: int = 4, rows_per_session: int = 8) -> pd.DataFrame:
    rng = np.random.default_rng(42)
    records = []
    base_time = pd.Timestamp("2026-01-01T00:00:00Z")
    for s in range(n_sessions):
        session_start = base_time + pd.Timedelta(days=s)
        cpu_level = 15.0 + s * 10.0
        for i in range(rows_per_session):
            soc = max(5.0, 100.0 - i * (95.0 / (rows_per_session - 1)))
            cpu = float(np.clip(cpu_level + rng.normal(0, 2.0), 5.0, 95.0))
            mem = float(np.clip(45.0 + rng.normal(0, 3.0), 10.0, 95.0))
            brightness = 50.0 + (s % 2) * 20.0
            discharge_rate = 8.0 + 0.15 * cpu + 0.05 * brightness
            remaining_sec = max(0.0, (soc - 5.0) / discharge_rate * 3600.0)
            records.append(
                {
                    "sample_id": f"s{s}-r{i}",
                    "session_id": s,
                    "recorded_at_battery": session_start + pd.Timedelta(seconds=i * 60),
                    "percent": soc,
                    "plugged": False,
                    "cpu_percent": cpu,
                    "memory_percent": mem,
                    "gpu_percent": np.nan,
                    "thermal_zone_celsius": 45.0 + 0.2 * cpu,
                    "screen_brightness_percent": brightness,
                    "power_mode": "Balanced" if s % 2 == 0 else "Best performance",
                    "uptime_seconds": 3600 + i * 60,
                    "cpu_percent_rolling_mean": cpu,
                    "memory_percent_rolling_mean": mem,
                    "process_cpu_percent_sum": cpu * 0.8,
                    "process_memory_percent_mean": 1.5,
                    "process_count": 120,
                    "background_process_count": 90,
                    "discharge_rate_percent_per_hour": discharge_rate,
                    "remaining_discharge_seconds_observed": remaining_sec,
                    "device_id": f"dev-{s % 2}",
                }
            )
    return pd.DataFrame(records)


def _make_health_frame(n_obs: int = 16, span_days: int = 60) -> pd.DataFrame:
    dates = pd.date_range(
        "2026-01-01T00:00:00Z",
        end=pd.Timestamp("2026-01-01T00:00:00Z") + pd.Timedelta(days=span_days),
        periods=n_obs,
    )
    design = 50000
    full = [int(48000 - i * 200) for i in range(n_obs)]
    return pd.DataFrame(
        {
            "recorded_at": dates,
            "design_capacity_mwh": [design] * n_obs,
            "full_charge_capacity_mwh": full,
            "health_percent_calculated": [f / design * 100.0 for f in full],
            "cycle_count": [10 + i * 3 for i in range(n_obs)],
        }
    )


def _make_snapshot(plugged: bool = False) -> MonitorSnapshot:
    return MonitorSnapshot(
        battery=BatteryReading(
            percent=68.0,
            plugged=plugged,
            seconds_left=7200 if not plugged else None,
            design_capacity_mwh=50000,
            full_charge_capacity_mwh=42500,
            health_percent=85.0,
            cycle_count=120,
            rate_mw=12000 if not plugged else None,
            voltage_mv=11400,
        ),
        system=SystemReading(
            cpu_percent=28.0,
            memory_percent=52.0,
            screen_brightness_percent=60,
            power_mode="Balanced",
            uptime_seconds=5400,
            manufacturer="TestVendor",
            model="TestLaptop",
            os_version="Windows 11",
        ),
        processes=[
            ProcessReading(
                recorded_at="2026-01-01T00:00:00+00:00",
                pid=101,
                name="browser.exe",
                cpu_percent=14.0,
                memory_percent=8.0,
                memory_rss_bytes=600 * 1024 * 1024,
                has_visible_window=True,
            ),
            ProcessReading(
                recorded_at="2026-01-01T00:00:00+00:00",
                pid=102,
                name="browser.exe",
                cpu_percent=6.0,
                memory_percent=4.0,
                memory_rss_bytes=300 * 1024 * 1024,
                has_visible_window=False,
            ),
            ProcessReading(
                recorded_at="2026-01-01T00:00:00+00:00",
                pid=202,
                name="updater.exe",
                cpu_percent=12.0,
                memory_percent=2.0,
                memory_rss_bytes=120 * 1024 * 1024,
                has_visible_window=False,
            ),
        ],
        startup_apps=[
            StartupApplication(name="OneDrive", command="onedrive.exe", source="HKCU_Run", enabled=True),
            StartupApplication(name="OldTool", command="old.exe", source="HKCU_Run", enabled=False),
            StartupApplication(name="VendorSvc", command="svc.exe", source="HKLM_Run", enabled=None),
        ],
    )


def test_format_duration_hours_minutes():
    assert format_duration_hours_minutes(5400) == (1, 30, "1h 30m")
    assert format_duration_hours_minutes(None) == (None, None, None)
    assert format_duration_hours_minutes(-10) == (None, None, None)


def test_splits_prevent_session_and_device_leakage():
    frame = _make_runtime_frame(n_sessions=4, rows_per_session=6)
    session_split = split_sessions_chronologically(frame, session_col="session_id", test_fraction=0.25)
    assert session_split.strategy == "session_chronological"
    assert set(session_split.train["session_id"]).isdisjoint(set(session_split.test["session_id"]))

    device_split = split_sessions_chronologically(frame, device_col="device_id", test_fraction=0.5)
    assert device_split.strategy == "device_grouped_chronological"
    assert set(device_split.train["device_id"]).isdisjoint(set(device_split.test["device_id"]))

    row_split = split_chronologically(_make_health_frame(10, 30), time_col="recorded_at", test_fraction=0.2)
    assert row_split.train["recorded_at"].max() <= row_split.test["recorded_at"].min()


def test_runtime_insufficient_data_and_honest_fallbacks(tmp_path):
    report = train_runtime_models(pd.DataFrame(), model_dir=tmp_path)
    assert report["status"] == "insufficient_data"
    assert report["artifact_saved"] is False

    charging = predict_runtime({"percent": 80.0}, plugged=True, os_seconds_left=5000)
    assert charging["status"] == "charging"
    assert charging["predicted_seconds"] is None

    rate_fb = predict_runtime({"percent": 55.0, "discharge_rate_percent_per_hour": 10.0}, plugged=False)
    assert rate_fb["status"] == "fallback"
    assert rate_fb["source"] == "estimated"
    assert rate_fb["formatted"] == "5h 00m"

    os_fb = predict_runtime({"percent": 55.0}, plugged=False, os_seconds_left=3600)
    assert os_fb["status"] == "fallback"
    assert os_fb["source"] == "estimated"
    assert os_fb["model_name"] == "os_battery_estimate"


def test_runtime_training_comparison_persistence_and_explainability(tmp_path):
    df = _make_runtime_frame(n_sessions=4, rows_per_session=8)
    report = train_runtime_models(df, model_dir=tmp_path, min_rows=16, min_sessions=2)

    assert report["status"] == "trained"
    assert report["artifact_saved"] is True
    assert {"baseline_median", "linear_regression", "random_forest", "xgboost"}.issubset(
        report["models"].keys()
    )
    assert report["selected_model"] is not None

    pred = predict_runtime(df.iloc[0].to_dict(), plugged=False, model_dir=tmp_path)
    assert pred["status"] == "ready"
    assert pred["source"] == "predicted"
    assert pred["predicted_seconds"] is not None
    assert pred["formatted"] is not None

    from batterysense.ml.artifacts import load_artifact

    bundle, meta = load_artifact(tmp_path, "runtime_model")
    assert bundle is not None and meta is not None
    explanation = explain_runtime_prediction(df.iloc[0].to_dict(), bundle)
    assert explanation["status"] == "ready"
    assert explanation["method"] in {"shap", "model_native_fallback"}
    assert len(explanation["local_contributions"]) > 0


def test_battery_health_measured_guard_and_forecast(tmp_path):
    missing = compute_current_health(design_capacity_mwh=None, full_charge_capacity_mwh=40000)
    assert missing["status"] == "unavailable"
    assert missing["health_percent"] is None

    measured = compute_current_health(design_capacity_mwh=50000, full_charge_capacity_mwh=42500, cycle_count=100)
    assert measured["status"] == "ready"
    assert measured["source"] == "measured"
    assert measured["health_percent"] == 85.0
    assert measured["condition"] == "good"

    short_df = _make_health_frame(n_obs=4, span_days=2)
    guarded = analyze_battery_health(short_df, model_dir=tmp_path)
    assert guarded["degradation_forecast"]["status"] == "insufficient_data"
    assert guarded["degradation_forecast"]["estimated_months_to_80_percent"] is None

    long_df = _make_health_frame(n_obs=16, span_days=60)
    forecast = analyze_battery_health(long_df, model_dir=tmp_path)
    assert forecast["degradation_forecast"]["status"] == "ready"
    assert forecast["degradation_forecast"]["source"] == "predicted"
    assert forecast["degradation_forecast"]["artifact_saved"] is True
    assert "90_days" in forecast["degradation_forecast"]["horizons"]
    assert forecast["degradation_forecast"]["estimated_months_to_80_percent"] is not None


def test_anomaly_detection_context_and_labeled_eval(tmp_path):
    empty_res = train_anomaly_detector(pd.DataFrame(), model_dir=tmp_path)
    assert empty_res["status"] == "insufficient_data"

    df = _make_runtime_frame(n_sessions=4, rows_per_session=8)
    # Inject two clear abnormal drain spikes.
    df.loc[5, "discharge_rate_percent_per_hour"] = 95.0
    df.loc[15, "discharge_rate_percent_per_hour"] = 98.0
    df["is_known_anomaly"] = 0
    df.loc[[5, 15], "is_known_anomaly"] = 1

    train_res = train_anomaly_detector(
        df, model_dir=tmp_path, min_rows=16, contamination=0.08, label_column="is_known_anomaly"
    )
    assert train_res["status"] == "trained"
    assert train_res["artifact_saved"] is True
    assert train_res["evaluation"]["labeled_evaluation_available"] is True

    suppressed = detect_drain_anomaly(df.iloc[5].to_dict(), plugged=True, model_dir=tmp_path)
    assert suppressed["status"] == "not_applicable"
    assert suppressed["is_anomaly"] is False

    spike = df.iloc[5].to_dict()
    spike["cpu_percent"] = 85.0
    detected = detect_drain_anomaly(
        spike, plugged=False, power_mode="High performance", model_dir=tmp_path
    )
    assert detected["status"] == "ready"
    assert detected["severity"] in {"none", "low", "medium", "high"}
    if detected["is_anomaly"]:
        assert detected["context_adjusted"] is True


def test_application_and_startup_analysis():
    snap = _make_snapshot()
    apps = analyze_applications(snap.processes)
    assert apps["status"] == "ready"
    assert apps["unique_applications"] == 2
    assert apps["top_applications"][0]["name"] == "browser.exe"
    assert apps["top_applications"][0]["estimated_power_label"] == "correlated_activity_estimate_only"
    assert any(item["name"] == "updater.exe" for item in apps["top_background_applications"])

    startups = analyze_startup_applications(snap.startup_apps)
    assert startups["total_entries"] == 3
    assert startups["enabled_count"] == 1
    assert startups["disabled_count"] == 1
    assert startups["unknown_status_count"] == 1


def test_unified_service_end_to_end_json_serializable(tmp_path):
    service = BatterySenseMLService(model_dir=tmp_path)
    empty_pipeline = PipelineResult(
        batteries=pd.DataFrame(),
        systems=pd.DataFrame(),
        processes=pd.DataFrame(),
        startups=pd.DataFrame(),
        merged=pd.DataFrame(),
        quality={"source_row_counts": {}},
    )
    train_report = service.train_from_pipeline_result(empty_pipeline)
    assert train_report["runtime_prediction"]["status"] == "insufficient_data"
    assert (tmp_path / "model_evaluation_report.json").exists()

    analysis = service.analyze_snapshot(_make_snapshot(plugged=False), history=empty_pipeline)
    encoded = json.dumps(analysis)
    assert encoded
    assert analysis["metadata"]["local_only"] is True
    assert analysis["runtime_prediction"]["source"] == "estimated"
    assert analysis["battery_health"]["current_health"]["source"] == "measured"
    assert analysis["battery_health"]["degradation_forecast"]["status"] == "insufficient_data"
    assert analysis["drain_anomaly"]["status"] == "insufficient_data"
    assert analysis["explanations"]["status"] == "insufficient_data"


def test_hardware_wattage_fallback_and_endpoint_percent():
    est = predict_runtime(
        {"percent": 60.0, "rate_mw": 10000},
        plugged=False,
        capacity_mwh=50000,
        endpoint_percent=10.0,
    )
    assert est["status"] == "fallback"
    assert est["source"] == "estimated"
    assert est["prediction_origin"] == "hardware_wattage_estimate"
    assert est["endpoint_percent"] == 10.0
    # Usable energy = 50% of 50,000 mWh = 25,000 mWh; at 10,000 mW -> 2.5 hours.
    assert est["formatted"] == "2h 30m"


def test_partial_session_provisional_model_upgrades_automatically_to_observed(tmp_path):
    partial_df = _make_runtime_frame(n_sessions=4, rows_per_session=6)
    partial_df["remaining_discharge_seconds_partial_est"] = partial_df["remaining_discharge_seconds_observed"]
    partial_df["remaining_discharge_seconds_observed"] = np.nan

    partial_pipeline = PipelineResult(
        batteries=pd.DataFrame(),
        systems=pd.DataFrame(),
        processes=pd.DataFrame(),
        startups=pd.DataFrame(),
        merged=partial_df,
        quality={"source_row_counts": {}, "partial_runtime_estimates_ready": True},
    )

    service = BatterySenseMLService(model_dir=tmp_path)
    first_analysis = service.analyze_snapshot(
        _make_snapshot(plugged=False),
        history=partial_pipeline,
        auto_retrain=True,
        endpoint_percent=5.0,
    )
    assert first_analysis["metadata"]["auto_retrain"]["retrained"] is True
    assert first_analysis["runtime_prediction"]["status"] == "provisional"
    assert first_analysis["runtime_prediction"]["source"] == "estimated"
    assert first_analysis["runtime_prediction"]["is_provisional"] is True

    # Now supply genuine complete observed sessions and verify automatic upgrade.
    observed_df = _make_runtime_frame(n_sessions=4, rows_per_session=6)
    observed_pipeline = PipelineResult(
        batteries=pd.DataFrame(),
        systems=pd.DataFrame(),
        processes=pd.DataFrame(),
        startups=pd.DataFrame(),
        merged=observed_df,
        quality={"source_row_counts": {}, "runtime_labels_ready": True},
    )
    upgraded = service.analyze_snapshot(
        _make_snapshot(plugged=False),
        history=observed_pipeline,
        auto_retrain=True,
        endpoint_percent=5.0,
    )
    assert upgraded["metadata"]["auto_retrain"]["retrained"] is True
    assert upgraded["runtime_prediction"]["status"] == "ready"
    assert upgraded["runtime_prediction"]["source"] == "predicted"
    assert upgraded["runtime_prediction"]["is_provisional"] is False

    # Verify a later provisional run will NOT overwrite the observed model.
    downgrade_attempt = train_runtime_models(
        partial_df, model_dir=tmp_path, min_rows=16, min_sessions=2, allow_partial_targets=True
    )
    assert downgrade_attempt["status"] == "kept_existing_observed_model"
