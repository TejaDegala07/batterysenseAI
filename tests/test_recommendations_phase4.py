from __future__ import annotations

import json

import pandas as pd

from batterysense.ml.service import BatterySenseMLService
from batterysense.models import (
    BatteryReading,
    MonitorSnapshot,
    ProcessReading,
    StartupApplication,
    SystemReading,
)
from batterysense.preprocessing.pipeline import PipelineResult
from batterysense.recommendations.alerts import generate_smart_alerts
from batterysense.recommendations.engine import generate_recommendations
from batterysense.recommendations.safety import (
    classify_process,
    classify_startup_app,
    is_protected_process,
    is_protected_startup,
)
from batterysense.recommendations.service import BatterySenseAdvisorService
from batterysense.recommendations.whatif import generate_default_scenarios, simulate_what_if


def _make_discharging_snapshot() -> MonitorSnapshot:
    return MonitorSnapshot(
        battery=BatteryReading(
            percent=18.0,
            plugged=False,
            seconds_left=3600,
            design_capacity_mwh=50000,
            full_charge_capacity_mwh=38000,
            health_percent=76.0,
            cycle_count=260,
            rate_mw=11000,
            voltage_mv=11100,
        ),
        system=SystemReading(
            cpu_percent=42.0,
            memory_percent=65.0,
            thermal_zone_celsius=78.0,
            screen_brightness_percent=90,
            power_mode="High performance",
            uptime_seconds=7200,
        ),
        processes=[
            ProcessReading(
                recorded_at="2026-01-01T00:00:00+00:00",
                pid=4,
                name="System",
                cpu_percent=25.0,
                memory_percent=1.0,
                memory_rss_bytes=50 * 1024 * 1024,
                has_visible_window=False,
            ),
            ProcessReading(
                recorded_at="2026-01-01T00:00:00+00:00",
                pid=100,
                name="MsMpEng.exe",
                cpu_percent=20.0,
                memory_percent=3.0,
                memory_rss_bytes=250 * 1024 * 1024,
                has_visible_window=False,
            ),
            ProcessReading(
                recorded_at="2026-01-01T00:00:00+00:00",
                pid=200,
                name="updater.exe",
                cpu_percent=18.0,
                memory_percent=4.0,
                memory_rss_bytes=220 * 1024 * 1024,
                has_visible_window=False,
            ),
            ProcessReading(
                recorded_at="2026-01-01T00:00:00+00:00",
                pid=300,
                name="chrome.exe",
                cpu_percent=22.0,
                memory_percent=14.0,
                memory_rss_bytes=900 * 1024 * 1024,
                has_visible_window=True,
            ),
        ],
        startup_apps=[
            StartupApplication(name="Windows Defender", command="defender.exe", source="HKLM_Run", enabled=True),
            StartupApplication(name="Discord", command="discord.exe", source="HKCU_Run", enabled=True),
            StartupApplication(name="OldDisabledApp", command="old.exe", source="HKCU_Run", enabled=False),
        ],
    )


def test_essential_windows_security_and_driver_protection():
    assert is_protected_process("System") is True
    assert classify_process("svchost.exe") == "essential_os"
    assert is_protected_process("MsMpEng.exe") is True
    assert classify_process("SecurityHealthSystray.exe") == "security"
    assert is_protected_process("nvcontainer.exe") is True
    assert classify_process("Realtek Audio Driver") == "driver_hardware"
    assert is_protected_process("chrome.exe") is False

    assert is_protected_startup("Windows Defender") is True
    assert is_protected_startup("desktop.ini") is True
    assert classify_startup_app("Discord") == "review_optional"
    assert is_protected_startup("Discord") is False


def test_personalized_recommendations_protect_system_apps_and_cover_categories(tmp_path):
    ml_service = BatterySenseMLService(model_dir=tmp_path)
    analysis = ml_service.analyze_snapshot(_make_discharging_snapshot(), auto_retrain=False)
    rec_report = generate_recommendations(analysis)

    assert rec_report["status"] == "ready"
    recs = rec_report["recommendations"]
    flagged_apps = {r.get("application_name") for r in recs}

    # Essential OS and security software MUST NEVER be flagged.
    assert "System" not in flagged_apps
    assert "MsMpEng.exe" not in flagged_apps
    assert "Windows Defender" not in flagged_apps
    assert "OldDisabledApp" not in flagged_apps

    # Real user/background/startup/system optimization opportunities ARE flagged.
    assert "updater.exe" in flagged_apps
    assert "chrome.exe" in flagged_apps
    assert "Discord" in flagged_apps

    categories = {r["category"] for r in recs}
    assert "background_application" in categories
    assert "resource_intensive_application" in categories
    assert "startup_application" in categories
    assert "screen_brightness" in categories
    assert "power_mode" in categories
    assert "battery_degradation" in categories

    assert all(r["requires_user_approval"] is True for r in recs)
    assert all(r["auto_applied"] is False for r in recs)


def test_smart_alerts_respect_telemetry_and_charging_state(tmp_path):
    ml_service = BatterySenseMLService(model_dir=tmp_path)
    analysis = ml_service.analyze_snapshot(_make_discharging_snapshot(), auto_retrain=False)
    alerts = generate_smart_alerts(analysis)
    alert_ids = {a["id"] for a in alerts}

    assert "low_battery" in alert_ids
    assert "high_temperature_warning" in alert_ids
    assert "battery_health_fair" in alert_ids
    assert "bg_high_cpu_updater.exe" in alert_ids


def test_what_if_heuristic_fallback_and_charging_suppression():
    base_runtime = {"predicted_seconds": 3600.0, "formatted": "1h 00m"}
    features = {
        "plugged": False,
        "screen_brightness_percent": 90,
        "power_mode": "High performance",
        "cpu_percent": 40.0,
        "background_process_count": 10,
    }
    res = simulate_what_if(
        features,
        baseline_runtime=base_runtime,
        scenario_name="lower_brightness",
        description="Lower brightness",
        target_brightness_percent=50,
    )
    assert res["status"] == "ready"
    assert res["source"] == "heuristic_estimate"
    assert res["delta_minutes"] > 0

    charging_res = simulate_what_if(
        {**features, "plugged": True},
        baseline_runtime=base_runtime,
        scenario_name="lower_brightness",
        description="Lower brightness",
        target_brightness_percent=50,
    )
    assert charging_res["status"] == "not_applicable"


def test_unified_advisor_service_json_serializable(tmp_path):
    advisor = BatterySenseAdvisorService(model_dir=tmp_path)
    history = PipelineResult(
        batteries=pd.DataFrame(),
        systems=pd.DataFrame(),
        processes=pd.DataFrame(),
        startups=pd.DataFrame(),
        merged=pd.DataFrame(),
        quality={"source_row_counts": {}},
    )
    payload = advisor.advise_snapshot(_make_discharging_snapshot(), history=history, auto_retrain=False)
    encoded = json.dumps(payload)
    assert encoded
    assert payload["recommendations"]["total_recommendations"] > 0
    assert payload["smart_alerts"]["total_alerts"] > 0
    assert payload["what_if_analysis"]["total_scenarios"] > 0
    assert payload["what_if_analysis"]["mode"] == "heuristic_estimate"
