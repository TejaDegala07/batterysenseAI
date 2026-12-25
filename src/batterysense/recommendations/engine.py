"""Hybrid personalized battery recommendation engine grounded in real telemetry and ML outputs."""

from __future__ import annotations

from collections import Counter
from typing import Any

import pandas as pd

from batterysense.preprocessing.pipeline import PipelineResult
from batterysense.recommendations.safety import (
    classify_process,
    classify_startup_app,
    is_protected_process,
    is_protected_startup,
)


def _frequent_applications(history: PipelineResult | None, min_appearances: int = 3) -> list[dict[str, Any]]:
    """Identify frequently active non-essential applications across historical process snapshots."""
    if history is None or history.processes.empty or "name" not in history.processes.columns:
        return []
    df = history.processes.copy()
    if "sample_id" not in df.columns or df["sample_id"].isna().all():
        return []
    total_samples = int(df["sample_id"].dropna().nunique())
    if total_samples < min_appearances:
        return []

    seen_per_sample = df.dropna(subset=["sample_id", "name"]).drop_duplicates(subset=["sample_id", "name"])
    counts = Counter(seen_per_sample["name"].astype(str))
    cpu_col = pd.to_numeric(df["cpu_percent"], errors="coerce") if "cpu_percent" in df.columns else None
    mean_cpu: dict[str, float] = {}
    if cpu_col is not None:
        tmp = df.assign(_cpu=cpu_col).dropna(subset=["name", "_cpu"])
        mean_cpu = {str(k): round(float(v), 2) for k, v in tmp.groupby("name")["_cpu"].mean().items()}

    results: list[dict[str, Any]] = []
    for name, count in counts.most_common(15):
        if is_protected_process(name):
            continue
        ratio = count / total_samples
        if count >= min_appearances and ratio >= 0.5 and mean_cpu.get(name, 0.0) >= 3.0:
            results.append(
                {
                    "name": name,
                    "appearances": count,
                    "total_samples": total_samples,
                    "presence_ratio": round(ratio, 2),
                    "mean_cpu_percent": mean_cpu.get(name),
                }
            )
    return results[:5]


def generate_recommendations(
    analysis: dict[str, Any],
    *,
    history: PipelineResult | None = None,
    max_app_recommendations: int = 5,
    max_startup_recommendations: int = 5,
) -> dict[str, Any]:
    """Produce structured, personalized, read-only recommendations from Phase 3 analysis."""
    recommendations: list[dict[str, Any]] = []
    snap = analysis.get("snapshot_summary", {})
    plugged = snap.get("plugged")
    battery_pct = snap.get("battery_percent")
    brightness = snap.get("screen_brightness_percent")
    power_mode = snap.get("power_mode")
    thermal_c = snap.get("thermal_zone_celsius")

    health_info = analysis.get("battery_health", {})
    current_health = health_info.get("current_health", {})
    forecast = health_info.get("degradation_forecast", {})
    anomaly = analysis.get("drain_anomaly", {})
    apps = analysis.get("application_analysis", {})
    startups = analysis.get("startup_analysis", {})
    explanations = analysis.get("explanations", {})

    # Build lookup of longitudinal CPU-vs-discharge correlations when available.
    corr_map: dict[str, dict[str, Any]] = {
        str(item["name"]).lower(): item
        for item in apps.get("discharge_correlations", {}).get("items", [])
    }

    # 1. Resource-intensive & background applications (never flag protected Windows/security/drivers).
    app_recs: list[dict[str, Any]] = []
    for app in apps.get("top_applications", []):
        name = str(app.get("name") or "")
        if not name or is_protected_process(name):
            continue
        cpu = app.get("cpu_percent_sum")
        mem = app.get("memory_percent_sum")
        rss_mb = app.get("memory_rss_mb")
        is_bg = app.get("is_background")
        score = float(app.get("activity_score") or 0.0)
        corr = corr_map.get(name.lower())

        qualifies = (
            (cpu is not None and cpu >= 10.0)
            or (is_bg is True and cpu is not None and cpu >= 5.0)
            or score >= 15.0
            or corr is not None
        )
        if not qualifies:
            continue

        if corr is not None:
            impact = "high" if corr["cpu_discharge_pearson_r"] >= 0.6 else "moderate"
            confidence = "high" if corr["paired_samples"] >= 20 else "medium"
            reason = (
                f"'{name}' shows elevated resource activity (CPU: {cpu}%, RAM: {mem}%) and a "
                f"positive historical association with discharge rate (r = {corr['cpu_discharge_pearson_r']}). "
                "Note: CPU/RAM reflect activity, not directly measured wattage."
            )
            evidence_source = "activity_and_discharge_correlation"
        elif is_bg is True:
            impact = "moderate" if (cpu or 0.0) >= 10.0 else "low"
            confidence = "medium"
            reason = (
                f"'{name}' is running in the background without a visible window "
                f"(CPU: {cpu}%, RAM: {mem}%). Background activity may increase drain while unplugged."
            )
            evidence_source = "background_resource_activity"
        else:
            impact = "moderate" if score >= 25.0 else "low"
            confidence = "medium" if cpu is not None else "low"
            reason = (
                f"'{name}' is currently a top resource consumer (CPU: {cpu}%, RAM: {mem}%). "
                "Reducing active load can help lower discharge rate."
            )
            evidence_source = "current_resource_activity"

        action = (
            f"Review '{name}' and close or pause it if you are not actively using it."
            if is_bg is True
            else f"Consider closing unused tabs/tasks in '{name}' when running on battery."
        )
        entry = {
            "id": f"app_{name.lower().replace(' ', '_')}",
            "category": "background_application" if is_bg is True else "resource_intensive_application",
            "priority": "high" if impact == "high" else "medium" if impact == "moderate" else "low",
            "title": f"Review '{name}' ({'Background' if is_bg is True else 'Active'} Activity)",
            "application_name": name,
            "process_classification": classify_process(name),
            "cpu_percent": cpu,
            "memory_percent": mem,
            "memory_rss_mb": rss_mb,
            "is_background": is_bg,
            "estimated_battery_impact": impact,
            "estimated_power_label": "correlated_activity_estimate_only",
            "reason": reason,
            "suggested_action": action,
            "confidence": confidence,
            "evidence_source": evidence_source,
            "requires_user_approval": True,
            "auto_applied": False,
        }
        recommendations.append(entry)
        app_recs.append(entry)
        if len(app_recs) >= max_app_recommendations:
            break

    # 2. Frequently active applications (historical pattern insight).
    frequent_apps = _frequent_applications(history)
    for freq in frequent_apps:
        name = freq["name"]
        if any(r.get("application_name") == name for r in app_recs):
            continue
        recommendations.append(
            {
                "id": f"freq_app_{name.lower().replace(' ', '_')}",
                "category": "frequent_application",
                "priority": "low",
                "title": f"Frequently Active App: '{name}'",
                "application_name": name,
                "estimated_battery_impact": "low",
                "reason": (
                    f"'{name}' appeared in {freq['appearances']}/{freq['total_samples']} recent snapshots "
                    f"with average CPU activity of {freq['mean_cpu_percent']}%."
                ),
                "suggested_action": f"Check whether '{name}' needs to remain running continuously when on battery.",
                "confidence": "medium",
                "evidence": freq,
                "evidence_source": "historical_process_frequency",
                "requires_user_approval": True,
                "auto_applied": False,
            }
        )

    # 3. Startup application analysis (read-only; protects essential OS/security/drivers).
    startup_recommendations: list[dict[str, Any]] = []
    for item in startups.get("entries", []):
        name = str(item.get("name") or "")
        enabled = item.get("enabled")
        if enabled is False:
            continue
        if is_protected_startup(name, item.get("source")):
            continue
        classification = classify_startup_app(name, item.get("source"))
        if classification not in {"review_optional", "user_review"}:
            continue
        impact = "moderate" if classification == "review_optional" and enabled is True else "low"
        confidence = "medium" if enabled is True else "low"
        status_label = "enabled" if enabled is True else "status unknown"
        rec = {
            "id": f"startup_{name.lower().replace(' ', '_')}",
            "category": "startup_application",
            "priority": "medium" if impact == "moderate" else "low",
            "title": f"Review Startup Entry: '{name}'",
            "application_name": name,
            "source": item.get("source"),
            "enabled": enabled,
            "classification": classification,
            "estimated_battery_impact": impact,
            "reason": (
                f"Startup entry '{name}' ({status_label}, source: {item.get('source')}) is not classified as "
                "essential Windows/security/driver software. Optional startup apps can lengthen boot time "
                "and add ongoing background activity."
            ),
            "suggested_action": (
                f"Open Task Manager → Startup apps and consider disabling '{name}' if you do not need it at sign-in."
            ),
            "confidence": confidence,
            "evidence_source": "startup_inventory",
            "requires_user_approval": True,
            "auto_applied": False,
        }
        startup_recommendations.append(rec)
        recommendations.append(rec)
        if len(startup_recommendations) >= max_startup_recommendations:
            break

    # 4. Screen brightness optimization (only when actually measured and elevated on battery).
    if plugged is False and brightness is not None and brightness >= 70:
        target = max(40, int(brightness - 25))
        recommendations.append(
            {
                "id": "optimize_brightness",
                "category": "screen_brightness",
                "priority": "medium",
                "title": f"Lower Screen Brightness ({brightness}% → ~{target}%)",
                "estimated_battery_impact": "moderate",
                "reason": (
                    f"Screen brightness is currently {brightness}% while running on battery. "
                    "The display is typically one of the largest laptop power consumers."
                ),
                "suggested_action": f"Reduce brightness to around {target}% or enable adaptive brightness in Windows Settings.",
                "confidence": "high",
                "evidence": {"screen_brightness_percent": brightness, "plugged": False},
                "evidence_source": "measured_system_setting",
                "requires_user_approval": True,
                "auto_applied": False,
            }
        )

    # 5. Windows power mode optimization (only when measured and discharging).
    if plugged is False and power_mode is not None:
        mode_lower = str(power_mode).lower()
        if any(k in mode_lower for k in ("high performance", "best performance", "ultimate")):
            recommendations.append(
                {
                    "id": "optimize_power_mode",
                    "category": "power_mode",
                    "priority": "high",
                    "title": f"Switch Power Mode from '{power_mode}'",
                    "estimated_battery_impact": "high",
                    "reason": (
                        f"Active power scheme is '{power_mode}' while on battery, which favors responsiveness "
                        "over energy efficiency and increases discharge rate."
                    ),
                    "suggested_action": "Switch to 'Balanced' or 'Power saver' in Windows Settings → System → Power & battery.",
                    "confidence": "high",
                    "evidence": {"power_mode": power_mode, "plugged": False},
                    "evidence_source": "measured_system_setting",
                    "requires_user_approval": True,
                    "auto_applied": False,
                }
            )
        elif battery_pct is not None and battery_pct <= 25.0 and "balanced" in mode_lower:
            recommendations.append(
                {
                    "id": "low_battery_power_saver",
                    "category": "power_mode",
                    "priority": "medium",
                    "title": "Enable Power Saver at Low Battery",
                    "estimated_battery_impact": "moderate",
                    "reason": f"Battery is at {battery_pct:.0f}% on '{power_mode}' mode.",
                    "suggested_action": "Enable Windows Power saver / Energy saver to extend remaining runtime.",
                    "confidence": "high",
                    "evidence": {"battery_percent": battery_pct, "power_mode": power_mode},
                    "evidence_source": "measured_system_state",
                    "requires_user_approval": True,
                    "auto_applied": False,
                }
            )

    # 6. Charging habits & degradation protection.
    if plugged is True and battery_pct is not None and battery_pct >= 95.0:
        recommendations.append(
            {
                "id": "charging_habit_limit",
                "category": "charging_habits",
                "priority": "low",
                "title": "Avoid Prolonged 100% Charge on AC",
                "estimated_battery_impact": "low",
                "reason": (
                    f"Battery is at {battery_pct:.0f}% while connected to AC power. "
                    "Sustained high state-of-charge can accelerate chemical aging over months."
                ),
                "suggested_action": "If your laptop supports a battery charge limit (e.g. 80%), consider enabling it for desk use.",
                "confidence": "medium",
                "evidence": {"battery_percent": battery_pct, "plugged": True},
                "evidence_source": "measured_battery_state",
                "requires_user_approval": True,
                "auto_applied": False,
            }
        )

    health_pct = current_health.get("health_percent")
    if current_health.get("source") == "measured" and health_pct is not None and health_pct < 80.0:
        recommendations.append(
            {
                "id": "degradation_care",
                "category": "battery_degradation",
                "priority": "medium",
                "title": "Protect Aging Battery Capacity",
                "estimated_battery_impact": "moderate",
                "reason": (
                    f"Measured battery health is {health_pct:.1f}% of design capacity "
                    f"({current_health.get('full_charge_capacity_mwh')} / {current_health.get('design_capacity_mwh')} mWh)."
                ),
                "suggested_action": "Avoid frequent deep discharges below 15% and keep the laptop cool during heavy tasks.",
                "confidence": "high",
                "evidence": {
                    "health_percent": health_pct,
                    "cycle_count": current_health.get("cycle_count"),
                    "degradation_forecast_status": forecast.get("status"),
                },
                "evidence_source": "measured_battery_health",
                "requires_user_approval": True,
                "auto_applied": False,
            }
        )

    if thermal_c is not None and thermal_c >= 75.0:
        recommendations.append(
            {
                "id": "thermal_reduction",
                "category": "battery_degradation",
                "priority": "high" if thermal_c >= 85.0 else "medium",
                "title": "Reduce Thermal Load to Limit Wear",
                "estimated_battery_impact": "moderate",
                "reason": (
                    f"Measured ACPI thermal zone is {thermal_c:.1f} °C. Elevated heat accelerates "
                    "battery degradation and increases fan power consumption."
                ),
                "suggested_action": "Ensure vents are clear, use a hard flat surface, and reduce intensive background workloads.",
                "confidence": "medium",
                "evidence": {"thermal_zone_celsius": thermal_c},
                "evidence_source": "measured_thermal_zone",
                "requires_user_approval": True,
                "auto_applied": False,
            }
        )

    # 7. Explainable AI (SHAP) drain factor insights.
    if explanations.get("status") == "ready":
        for factor in explanations.get("drain_factors", [])[:2]:
            feature = factor.get("feature")
            mins = abs(float(factor.get("contribution_minutes") or 0.0))
            if mins < 1.0:
                continue
            recommendations.append(
                {
                    "id": f"xai_factor_{feature}",
                    "category": "explainable_ai_factor",
                    "priority": "medium",
                    "title": f"Model Factor Reducing Runtime: {feature}",
                    "estimated_battery_impact": "moderate" if mins >= 10.0 else "low",
                    "reason": (
                        f"Your local runtime model ({explanations.get('method')}) attributes approximately "
                        f"-{mins:.1f} min of predicted runtime to '{feature}'."
                    ),
                    "suggested_action": f"Monitor or reduce '{feature}' while discharging to check runtime impact.",
                    "confidence": "medium",
                    "evidence": factor,
                    "evidence_source": f"explainable_ai_{explanations.get('method')}",
                    "requires_user_approval": True,
                    "auto_applied": False,
                }
            )

    # 8. Abnormal drain alert response.
    if plugged is False and anomaly.get("is_anomaly") is True:
        recommendations.append(
            {
                "id": "investigate_abnormal_drain",
                "category": "abnormal_drain",
                "priority": "high",
                "title": "Investigate Abnormal Battery Drain",
                "estimated_battery_impact": "high",
                "reason": anomaly.get("reason") or "Discharge rate exceeds your normal baseline.",
                "suggested_action": (
                    "Check recently started background apps, browser tabs, or updates, and compare against "
                    "the top activity list."
                ),
                "confidence": "medium",
                "evidence": {
                    "anomaly_score": anomaly.get("anomaly_score"),
                    "severity": anomaly.get("severity"),
                    "contributing_factors": anomaly.get("contributing_factors", []),
                },
                "evidence_source": "isolation_forest_anomaly",
                "requires_user_approval": True,
                "auto_applied": False,
            }
        )

    priority_rank = {"high": 0, "medium": 1, "low": 2}
    recommendations.sort(key=lambda item: priority_rank.get(item["priority"], 3))

    return {
        "status": "ready" if recommendations else "no_action_needed",
        "total_recommendations": len(recommendations),
        "recommendations": recommendations,
        "application_recommendations_count": len(app_recs),
        "startup_recommendations_count": len(startup_recommendations),
        "frequent_applications": frequent_apps,
        "read_only_note": (
            "All recommendations are read-only suggestions grounded in available data. "
            "BatterySense AI never terminates processes, disables startup apps, or changes Windows settings automatically."
        ),
    }
