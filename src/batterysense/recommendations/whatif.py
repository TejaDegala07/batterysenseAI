"""What-if analysis estimating potential battery runtime impact of user adjustments."""

from __future__ import annotations

from typing import Any

from batterysense.ml.runtime import predict_runtime
from batterysense.ml.schemas import DEFAULT_ENDPOINT_PERCENT, format_duration_hours_minutes, json_safe
from batterysense.recommendations.safety import is_protected_process


def simulate_what_if(
    baseline_features: dict[str, Any],
    *,
    baseline_runtime: dict[str, Any],
    scenario_name: str,
    description: str,
    target_brightness_percent: int | None = None,
    target_power_mode: str | None = None,
    cpu_reduction_percent: float = 0.0,
    background_process_reduction: int = 0,
    runtime_bundle: dict[str, Any] | None = None,
    endpoint_percent: float = DEFAULT_ENDPOINT_PERCENT,
) -> dict[str, Any]:
    """Estimate how a hypothetical adjustment could affect remaining battery runtime.

    Uses the trained ML runtime regressor when available (``ml_model_simulation``);
    otherwise falls back transparently to a conservative heuristic anchored to the
    current baseline estimate (``heuristic_estimate``).
    """
    base_seconds = baseline_runtime.get("predicted_seconds")
    plugged = baseline_features.get("plugged")

    if plugged is True:
        return {
            "scenario": scenario_name,
            "description": description,
            "status": "not_applicable",
            "source": "not_applicable",
            "confidence": "none",
            "reason": "Device is plugged in / charging; what-if runtime gain applies while on battery.",
        }

    if base_seconds is None or base_seconds <= 0:
        return {
            "scenario": scenario_name,
            "description": description,
            "status": "insufficient_data",
            "source": "unavailable",
            "confidence": "none",
            "reason": "No baseline runtime prediction or estimate is available to compare against.",
        }

    modified = dict(baseline_features)
    changes: dict[str, Any] = {}

    if target_brightness_percent is not None:
        current_b = baseline_features.get("screen_brightness_percent")
        if current_b is not None:
            modified["screen_brightness_percent"] = max(0, min(100, int(target_brightness_percent)))
            changes["screen_brightness_percent"] = {"from": current_b, "to": modified["screen_brightness_percent"]}

    if target_power_mode is not None:
        current_pm = baseline_features.get("power_mode")
        if current_pm is not None:
            modified["power_mode"] = target_power_mode
            changes["power_mode"] = {"from": current_pm, "to": target_power_mode}

    if cpu_reduction_percent > 0:
        cur_cpu = baseline_features.get("cpu_percent")
        if cur_cpu is not None:
            new_cpu = max(0.0, float(cur_cpu) - float(cpu_reduction_percent))
            modified["cpu_percent"] = round(new_cpu, 2)
            changes["cpu_percent"] = {"from": cur_cpu, "to": modified["cpu_percent"]}
        cur_proc_cpu = baseline_features.get("process_cpu_percent_sum")
        if cur_proc_cpu is not None:
            modified["process_cpu_percent_sum"] = round(max(0.0, float(cur_proc_cpu) - float(cpu_reduction_percent)), 2)

    if background_process_reduction > 0:
        cur_bg = baseline_features.get("background_process_count")
        if cur_bg is not None:
            new_bg = max(0, int(cur_bg) - int(background_process_reduction))
            modified["background_process_count"] = new_bg
            changes["background_process_count"] = {"from": cur_bg, "to": new_bg}

    # Mode 1: Real ML model perturbation when a trained runtime model exists.
    if runtime_bundle is not None and "pipeline" in runtime_bundle:
        pred = predict_runtime(
            modified,
            plugged=False,
            bundle=runtime_bundle,
            endpoint_percent=endpoint_percent,
        )
        new_sec = pred.get("predicted_seconds")
        if new_sec is not None:
            delta_sec = float(new_sec) - float(base_seconds)
            _, _, base_fmt = format_duration_hours_minutes(base_seconds)
            _, _, new_fmt = format_duration_hours_minutes(new_sec)
            return json_safe(
                {
                    "scenario": scenario_name,
                    "description": description,
                    "status": "ready",
                    "source": "ml_model_simulation",
                    "is_provisional": bool(runtime_bundle.get("is_provisional", False)),
                    "confidence": "low" if runtime_bundle.get("is_provisional", False) else "medium",
                    "changes": changes,
                    "baseline_seconds": round(float(base_seconds), 1),
                    "baseline_formatted": base_fmt,
                    "estimated_seconds": round(float(new_sec), 1),
                    "estimated_formatted": new_fmt,
                    "delta_minutes": round(delta_sec / 60.0, 1),
                    "delta_percent": round((delta_sec / float(base_seconds)) * 100.0, 1),
                    "note": (
                        "Simulated by perturbing input features on your trained local ML model. "
                        "Actual battery gain depends on hardware and concurrent usage."
                    ),
                }
            )

    # Mode 2: Transparent conservative heuristic fallback (never claims ML precision).
    saving_fraction = 0.0
    if "screen_brightness_percent" in changes:
        drop = max(0.0, float(changes["screen_brightness_percent"]["from"]) - float(changes["screen_brightness_percent"]["to"]))
        # Conservative ~0.2% runtime gain per 1% brightness drop (capped).
        saving_fraction += min(0.18, drop * 0.002)

    if "power_mode" in changes:
        cur_mode = str(changes["power_mode"]["from"]).lower()
        new_mode = str(changes["power_mode"]["to"]).lower()
        if any(k in cur_mode for k in ("high performance", "best performance", "ultimate")):
            if "saver" in new_mode or "efficiency" in new_mode:
                saving_fraction += 0.12
            elif "balanced" in new_mode:
                saving_fraction += 0.07
        elif "balanced" in cur_mode and ("saver" in new_mode or "efficiency" in new_mode):
            saving_fraction += 0.06

    if "cpu_percent" in changes:
        drop = max(0.0, float(changes["cpu_percent"]["from"]) - float(changes["cpu_percent"]["to"]))
        saving_fraction += min(0.25, drop * 0.004)

    if "background_process_count" in changes:
        saving_fraction += min(0.05, int(background_process_reduction) * 0.005)

    saving_fraction = min(0.40, saving_fraction)
    # Converting power savings fraction s to runtime multiplier: 1 / (1 - s).
    new_sec = float(base_seconds) / max(0.60, 1.0 - saving_fraction)
    delta_sec = new_sec - float(base_seconds)
    _, _, base_fmt = format_duration_hours_minutes(base_seconds)
    _, _, new_fmt = format_duration_hours_minutes(new_sec)

    return json_safe(
        {
            "scenario": scenario_name,
            "description": description,
            "status": "ready",
            "source": "heuristic_estimate",
            "is_provisional": True,
            "confidence": "low",
            "changes": changes,
            "baseline_seconds": round(float(base_seconds), 1),
            "baseline_formatted": base_fmt,
            "estimated_seconds": round(new_sec, 1),
            "estimated_formatted": new_fmt,
            "delta_minutes": round(delta_sec / 60.0, 1),
            "delta_percent": round((delta_sec / float(base_seconds)) * 100.0, 1),
            "note": (
                "No trained ML runtime model exists yet. This is a conservative heuristic estimate "
                "anchored to your current fallback runtime, not a measured hardware saving or ML prediction."
            ),
        }
    )


def generate_default_scenarios(
    analysis: dict[str, Any],
    *,
    baseline_features: dict[str, Any],
    runtime_bundle: dict[str, Any] | None = None,
    endpoint_percent: float = DEFAULT_ENDPOINT_PERCENT,
) -> list[dict[str, Any]]:
    """Build relevant what-if scenarios tailored to the laptop's current measured state."""
    scenarios: list[dict[str, Any]] = []
    runtime = analysis.get("runtime_prediction", {})
    snap = analysis.get("snapshot_summary", {})
    apps = analysis.get("application_analysis", {})

    brightness = snap.get("screen_brightness_percent")
    if brightness is not None and brightness > 50:
        target_b = max(40, int(brightness - 25))
        scenarios.append(
            simulate_what_if(
                baseline_features,
                baseline_runtime=runtime,
                scenario_name="lower_brightness",
                description=f"Lower screen brightness from {brightness}% to {target_b}%",
                target_brightness_percent=target_b,
                runtime_bundle=runtime_bundle,
                endpoint_percent=endpoint_percent,
            )
        )

    power_mode = str(snap.get("power_mode") or "")
    if any(k in power_mode.lower() for k in ("high performance", "best performance", "ultimate")):
        scenarios.append(
            simulate_what_if(
                baseline_features,
                baseline_runtime=runtime,
                scenario_name="switch_to_balanced",
                description=f"Switch Windows power mode from '{power_mode}' to 'Balanced'",
                target_power_mode="Balanced",
                runtime_bundle=runtime_bundle,
                endpoint_percent=endpoint_percent,
            )
        )
    elif "balanced" in power_mode.lower():
        scenarios.append(
            simulate_what_if(
                baseline_features,
                baseline_runtime=runtime,
                scenario_name="enable_power_saver",
                description="Switch Windows power mode from 'Balanced' to 'Power saver'",
                target_power_mode="Power saver",
                runtime_bundle=runtime_bundle,
                endpoint_percent=endpoint_percent,
            )
        )

    heavy_app = next(
        (
            app for app in apps.get("top_applications", [])
            if not is_protected_process(app.get("name"))
            and (app.get("cpu_percent_sum") or 0.0) >= 8.0
        ),
        None,
    )
    if heavy_app is not None:
        cpu_drop = min(float(heavy_app.get("cpu_percent_sum") or 0.0), 40.0)
        scenarios.append(
            simulate_what_if(
                baseline_features,
                baseline_runtime=runtime,
                scenario_name=f"close_{str(heavy_app['name']).lower()}",
                description=f"Close or pause high-activity app '{heavy_app['name']}' (~{cpu_drop:.1f}% CPU activity)",
                cpu_reduction_percent=cpu_drop,
                background_process_reduction=int(heavy_app.get("process_count", 1)) if heavy_app.get("is_background") else 0,
                runtime_bundle=runtime_bundle,
                endpoint_percent=endpoint_percent,
            )
        )

    return scenarios
