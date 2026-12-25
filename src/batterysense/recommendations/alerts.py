"""Smart, de-noised battery alerts derived from genuine telemetry and ML outputs."""

from __future__ import annotations

from typing import Any

from batterysense.models import utc_now_iso
from batterysense.recommendations.safety import is_protected_process


def generate_smart_alerts(analysis: dict[str, Any]) -> list[dict[str, Any]]:
    """Generate contextual, non-destructive alerts without fabricating unsupported warnings."""
    alerts: list[dict[str, Any]] = []
    timestamp = analysis.get("metadata", {}).get("recorded_at") or utc_now_iso()
    snap = analysis.get("snapshot_summary", {})
    battery_pct = snap.get("battery_percent")
    plugged = snap.get("plugged")
    thermal_c = snap.get("thermal_zone_celsius")

    anomaly = analysis.get("drain_anomaly", {})
    health = analysis.get("battery_health", {}).get("current_health", {})
    apps = analysis.get("application_analysis", {})

    # 1. Abnormal battery drain alert (only while discharging).
    if plugged is False and anomaly.get("is_anomaly") is True:
        severity_map = {"high": "critical", "medium": "warning", "low": "info"}
        alert_sev = severity_map.get(str(anomaly.get("severity")), "warning")
        alerts.append(
            {
                "id": "abnormal_drain",
                "severity": alert_sev,
                "category": "drain_anomaly",
                "title": "Unusual Battery Drain Detected",
                "message": anomaly.get("reason")
                or "Current discharge pattern deviates from your learned normal baseline.",
                "evidence": {
                    "anomaly_score": anomaly.get("anomaly_score"),
                    "anomaly_severity": anomaly.get("severity"),
                    "context_adjusted": anomaly.get("context_adjusted", False),
                    "contributing_factors": anomaly.get("contributing_factors", []),
                },
                "requires_user_action": True,
                "timestamp": timestamp,
            }
        )

    # 2. Low / critical battery charge alert (discharging only).
    if plugged is False and battery_pct is not None:
        if battery_pct <= 10.0:
            alerts.append(
                {
                    "id": "critical_battery",
                    "severity": "critical",
                    "category": "battery_level",
                    "title": "Critical Battery Level",
                    "message": f"Battery is at {battery_pct:.0f}%. Connect your charger soon to avoid unexpected shutdown.",
                    "evidence": {"battery_percent": battery_pct, "plugged": False},
                    "requires_user_action": True,
                    "timestamp": timestamp,
                }
            )
        elif battery_pct <= 20.0:
            alerts.append(
                {
                    "id": "low_battery",
                    "severity": "warning",
                    "category": "battery_level",
                    "title": "Low Battery Level",
                    "message": f"Battery is at {battery_pct:.0f}%. Consider enabling Power Saver or plugging in.",
                    "evidence": {"battery_percent": battery_pct, "plugged": False},
                    "requires_user_action": True,
                    "timestamp": timestamp,
                }
            )

    # 3. Prolonged near-full charge reminder (charging only).
    if plugged is True and battery_pct is not None and battery_pct >= 95.0:
        alerts.append(
            {
                "id": "high_charge_plugged",
                "severity": "info",
                "category": "charging_habit",
                "title": "Battery Near Full on AC Power",
                "message": (
                    f"Battery is at {battery_pct:.0f}% while plugged in. Keeping lithium-ion batteries "
                    "constantly near 100% can accelerate long-term wear; consider using your manufacturer's "
                    "charge-limit feature (e.g. 80%) if available."
                ),
                "evidence": {"battery_percent": battery_pct, "plugged": True},
                "requires_user_action": False,
                "timestamp": timestamp,
            }
        )

    # 4. Thermal zone alert (only if hardware actually reports temperature).
    if thermal_c is not None:
        if thermal_c >= 85.0:
            alerts.append(
                {
                    "id": "high_temperature_critical",
                    "severity": "critical",
                    "category": "thermal",
                    "title": "High Thermal-Zone Temperature",
                    "message": (
                        f"Reported ACPI thermal zone is {thermal_c:.1f} °C. Sustained high temperatures "
                        "increase battery degradation and power draw. Check airflow and heavy tasks."
                    ),
                    "evidence": {"thermal_zone_celsius": thermal_c, "note": "ACPI thermal zone may not equal CPU die temperature."},
                    "requires_user_action": True,
                    "timestamp": timestamp,
                }
            )
        elif thermal_c >= 75.0:
            alerts.append(
                {
                    "id": "high_temperature_warning",
                    "severity": "warning",
                    "category": "thermal",
                    "title": "Elevated Thermal-Zone Temperature",
                    "message": (
                        f"Reported ACPI thermal zone is {thermal_c:.1f} °C. Consider reducing heavy workload "
                        "or ensuring laptop vents are unobstructed."
                    ),
                    "evidence": {"thermal_zone_celsius": thermal_c, "note": "ACPI thermal zone may not equal CPU die temperature."},
                    "requires_user_action": True,
                    "timestamp": timestamp,
                }
            )

    # 5. Battery health wear alert (measured capacity ratio only).
    health_pct = health.get("health_percent")
    if health.get("source") == "measured" and health_pct is not None:
        if health_pct < 65.0:
            alerts.append(
                {
                    "id": "battery_health_degraded",
                    "severity": "warning",
                    "category": "battery_health",
                    "title": "Significant Battery Wear Detected",
                    "message": (
                        f"Measured battery health is {health_pct:.1f}% of original design capacity. "
                        "Runtime will be noticeably shorter; plan for eventual battery service if needed."
                    ),
                    "evidence": {
                        "health_percent": health_pct,
                        "full_charge_capacity_mwh": health.get("full_charge_capacity_mwh"),
                        "design_capacity_mwh": health.get("design_capacity_mwh"),
                    },
                    "requires_user_action": False,
                    "timestamp": timestamp,
                }
            )
        elif health_pct < 80.0:
            alerts.append(
                {
                    "id": "battery_health_fair",
                    "severity": "info",
                    "category": "battery_health",
                    "title": "Moderate Battery Wear",
                    "message": (
                        f"Measured battery health is {health_pct:.1f}% of design capacity. "
                        "Avoiding deep discharges and high heat can help slow further wear."
                    ),
                    "evidence": {
                        "health_percent": health_pct,
                        "full_charge_capacity_mwh": health.get("full_charge_capacity_mwh"),
                        "design_capacity_mwh": health.get("design_capacity_mwh"),
                    },
                    "requires_user_action": False,
                    "timestamp": timestamp,
                }
            )

    # 6. High non-essential background CPU activity while discharging.
    if plugged is False:
        bg_high = [
            app for app in apps.get("top_background_applications", [])
            if not is_protected_process(app.get("name"))
            and (app.get("cpu_percent_sum") or 0.0) >= 15.0
        ]
        if bg_high:
            top = bg_high[0]
            alerts.append(
                {
                    "id": f"bg_high_cpu_{str(top.get('name', 'app')).lower()}",
                    "severity": "warning",
                    "category": "background_activity",
                    "title": f"High Background Activity: {top['name']}",
                    "message": (
                        f"'{top['name']}' is running without a visible window at {top['cpu_percent_sum']:.1f}% CPU "
                        "activity (not directly measured power wattage)."
                    ),
                    "evidence": {
                        "name": top["name"],
                        "cpu_percent_sum": top.get("cpu_percent_sum"),
                        "memory_percent_sum": top.get("memory_percent_sum"),
                        "estimated_power_label": "correlated_activity_estimate_only",
                    },
                    "requires_user_action": True,
                    "timestamp": timestamp,
                }
            )

    severity_rank = {"critical": 0, "warning": 1, "info": 2}
    alerts.sort(key=lambda item: severity_rank.get(item["severity"], 3))
    return alerts
