"""Read-only application resource activity and startup program analysis.

CPU and RAM values are strictly labeled as activity metrics and correlated estimates,
never as directly measured electrical power consumption.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

import numpy as np
import pandas as pd

from batterysense.ml.schemas import MIN_APP_CORRELATION_ROWS
from batterysense.models import ProcessReading, StartupApplication


APP_POWER_DISCLAIMER = (
    "Windows does not expose per-application wattage without kernel telemetry. "
    "Rankings reflect CPU/memory resource activity and optional correlation with system "
    "discharge rate — not directly measured power consumption."
)


def _activity_score(cpu_percent: float | None, memory_percent: float | None, is_background: bool | None) -> float:
    """Transparent composite activity indicator (0..100+ scale, higher = more active)."""
    cpu = max(0.0, float(cpu_percent)) if cpu_percent is not None and np.isfinite(cpu_percent) else 0.0
    mem = max(0.0, float(memory_percent)) if memory_percent is not None and np.isfinite(memory_percent) else 0.0
    # Weight CPU more strongly than resident memory because sustained CPU activity
    # typically associates more closely with dynamic power draw.
    base = 0.7 * cpu + 0.3 * mem
    if is_background:
        base *= 1.1
    return round(base, 3)


def analyze_applications(
    processes: list[ProcessReading] | pd.DataFrame,
    *,
    history_processes: pd.DataFrame | None = None,
    merged_history: pd.DataFrame | None = None,
    top_n: int = 10,
) -> dict[str, Any]:
    """Rank running and background applications by observed resource activity."""
    if isinstance(processes, pd.DataFrame):
        rows = processes.to_dict(orient="records")
    else:
        rows = [
            {
                "pid": p.pid,
                "name": p.name,
                "cpu_percent": p.cpu_percent,
                "memory_percent": p.memory_percent,
                "memory_rss_bytes": p.memory_rss_bytes,
                "has_visible_window": p.has_visible_window,
            }
            for p in processes
        ]

    if not rows:
        return {
            "status": "unavailable",
            "data_source": "unavailable",
            "total_processes": 0,
            "background_process_count": 0,
            "top_applications": [],
            "top_background_applications": [],
            "excessive_activity_candidates": [],
            "discharge_correlations": {
                "status": "insufficient_data",
                "reason": "No process snapshot available.",
                "items": [],
            },
            "note": APP_POWER_DISCLAIMER,
        }

    # Aggregate across multiple PIDs sharing the same process name (e.g. browser tabs/workers).
    grouped: dict[str, dict[str, Any]] = {}
    background_total = 0
    for row in rows:
        name = str(row.get("name") or "<unknown>")
        cpu_raw = row.get("cpu_percent")
        mem_raw = row.get("memory_percent")
        rss_raw = row.get("memory_rss_bytes")
        window_raw = row.get("has_visible_window")

        cpu = float(cpu_raw) if cpu_raw is not None and pd.notna(cpu_raw) else None
        mem = float(mem_raw) if mem_raw is not None and pd.notna(mem_raw) else None
        rss = int(rss_raw) if rss_raw is not None and pd.notna(rss_raw) else None
        has_window = None if window_raw is None or pd.isna(window_raw) else bool(window_raw)
        if has_window is False:
            background_total += 1

        entry = grouped.setdefault(
            name,
            {
                "name": name,
                "process_count": 0,
                "pids": [],
                "cpu_percent_sum": 0.0,
                "cpu_observed": False,
                "memory_percent_sum": 0.0,
                "memory_observed": False,
                "memory_rss_bytes_sum": 0,
                "any_visible_window": False,
                "all_background": True,
                "window_status_known": False,
            },
        )
        entry["process_count"] += 1
        if row.get("pid") is not None and pd.notna(row.get("pid")):
            entry["pids"].append(int(row["pid"]))
        if cpu is not None:
            entry["cpu_percent_sum"] += cpu
            entry["cpu_observed"] = True
        if mem is not None:
            entry["memory_percent_sum"] += mem
            entry["memory_observed"] = True
        if rss is not None:
            entry["memory_rss_bytes_sum"] += rss
        if has_window is not None:
            entry["window_status_known"] = True
            if has_window:
                entry["any_visible_window"] = True
                entry["all_background"] = False

    ranked: list[dict[str, Any]] = []
    for entry in grouped.values():
        cpu_val = round(entry["cpu_percent_sum"], 2) if entry["cpu_observed"] else None
        mem_val = round(entry["memory_percent_sum"], 2) if entry["memory_observed"] else None
        is_bg: bool | None
        if not entry["window_status_known"]:
            is_bg = None
        else:
            is_bg = bool(entry["all_background"] and not entry["any_visible_window"])
        score = _activity_score(cpu_val, mem_val, is_bg)
        ranked.append(
            {
                "name": entry["name"],
                "process_count": entry["process_count"],
                "cpu_percent_sum": cpu_val,
                "memory_percent_sum": mem_val,
                "memory_rss_mb": round(entry["memory_rss_bytes_sum"] / (1024 * 1024), 2),
                "is_background": is_bg,
                "activity_score": score,
                "estimated_power_label": "correlated_activity_estimate_only",
                "impact_level": _impact_level(score),
            }
        )

    ranked.sort(key=lambda item: (item["activity_score"], item["memory_rss_mb"]), reverse=True)
    top_apps = ranked[:top_n]
    top_background = [item for item in ranked if item["is_background"] is True][:top_n]
    excessive = [
        item for item in ranked
        if (item["activity_score"] >= 15.0)
        or (item["is_background"] is True and item["cpu_percent_sum"] is not None and item["cpu_percent_sum"] >= 5.0)
    ][:top_n]

    correlations = _compute_discharge_correlations(history_processes, merged_history)

    return {
        "status": "ready",
        "data_source": "measured_activity_estimate",
        "total_processes": len(rows),
        "unique_applications": len(grouped),
        "background_process_count": background_total,
        "top_applications": top_apps,
        "top_background_applications": top_background,
        "excessive_activity_candidates": excessive,
        "discharge_correlations": correlations,
        "note": APP_POWER_DISCLAIMER,
    }


def _impact_level(score: float) -> str:
    if score >= 35.0:
        return "high"
    if score >= 15.0:
        return "moderate"
    if score >= 5.0:
        return "low"
    return "minimal"


def _compute_discharge_correlations(
    history_processes: pd.DataFrame | None,
    merged_history: pd.DataFrame | None,
) -> dict[str, Any]:
    """Correlate per-app CPU activity with system discharge rate when enough paired history exists."""
    if (
        history_processes is None
        or merged_history is None
        or history_processes.empty
        or merged_history.empty
        or "sample_id" not in history_processes.columns
        or "sample_id" not in merged_history.columns
        or "discharge_rate_percent_per_hour" not in merged_history.columns
    ):
        return {
            "status": "insufficient_data",
            "reason": "Paired historical process and discharge-rate observations are required.",
            "items": [],
        }

    discharge = merged_history.dropna(subset=["sample_id", "discharge_rate_percent_per_hour"])[
        ["sample_id", "discharge_rate_percent_per_hour"]
    ].copy()
    discharge["discharge_rate_percent_per_hour"] = pd.to_numeric(
        discharge["discharge_rate_percent_per_hour"], errors="coerce"
    )
    discharge = discharge.dropna(subset=["discharge_rate_percent_per_hour"])
    if len(discharge) < MIN_APP_CORRELATION_ROWS:
        return {
            "status": "insufficient_data",
            "reason": (
                f"Need at least {MIN_APP_CORRELATION_ROWS} paired discharging samples; "
                f"found {len(discharge)}."
            ),
            "items": [],
        }

    proc = history_processes.dropna(subset=["sample_id", "name", "cpu_percent"]).copy()
    if proc.empty:
        return {
            "status": "insufficient_data",
            "reason": "No paired process CPU history available.",
            "items": [],
        }
    proc["cpu_percent"] = pd.to_numeric(proc["cpu_percent"], errors="coerce")
    per_app = proc.groupby(["sample_id", "name"], as_index=False)["cpu_percent"].sum()
    items: list[dict[str, Any]] = []
    for app_name, group in per_app.groupby("name"):
        joined = discharge.merge(group, on="sample_id", how="inner")
        if len(joined) < MIN_APP_CORRELATION_ROWS:
            continue
        if joined["cpu_percent"].std() == 0 or joined["discharge_rate_percent_per_hour"].std() == 0:
            continue
        corr = float(joined["cpu_percent"].corr(joined["discharge_rate_percent_per_hour"]))
        if np.isfinite(corr) and corr > 0.2:
            items.append(
                {
                    "name": str(app_name),
                    "paired_samples": int(len(joined)),
                    "cpu_discharge_pearson_r": round(corr, 4),
                    "interpretation": "positive_association_not_causation",
                }
            )
    items.sort(key=lambda item: item["cpu_discharge_pearson_r"], reverse=True)
    return {
        "status": "ready" if items else "no_strong_associations",
        "paired_discharge_samples": int(len(discharge)),
        "items": items[:10],
        "note": "Pearson correlation indicates association only, not causal energy measurement.",
    }


def analyze_startup_applications(startups: list[StartupApplication] | pd.DataFrame | None) -> dict[str, Any]:
    """Summarize read-only startup inventory without modifying system startup entries."""
    if startups is None:
        rows: list[dict[str, Any]] = []
    elif isinstance(startups, pd.DataFrame):
        rows = startups.to_dict(orient="records")
    else:
        rows = [
            {
                "name": s.name,
                "command": s.command,
                "source": s.source,
                "enabled": s.enabled,
            }
            for s in startups
        ]

    if not rows:
        return {
            "status": "unavailable",
            "total_entries": 0,
            "enabled_count": 0,
            "disabled_count": 0,
            "unknown_status_count": 0,
            "sources": {},
            "entries": [],
            "note": "No startup entries collected yet; inventory is read-only.",
        }

    # Deduplicate by (name, source) keeping latest seen record.
    dedup: dict[tuple[str, str], dict[str, Any]] = {}
    for row in rows:
        name = str(row.get("name") or "<unknown>")
        source = str(row.get("source") or "unknown")
        enabled_raw = row.get("enabled")
        enabled = None if enabled_raw is None or pd.isna(enabled_raw) else bool(enabled_raw)
        dedup[(name, source)] = {
            "name": name,
            "source": source,
            "enabled": enabled,
        }

    entries = sorted(dedup.values(), key=lambda item: (item["enabled"] is not True, item["name"].lower()))
    source_counts = dict(Counter(item["source"] for item in entries))
    enabled_count = sum(1 for item in entries if item["enabled"] is True)
    disabled_count = sum(1 for item in entries if item["enabled"] is False)
    unknown_count = sum(1 for item in entries if item["enabled"] is None)

    return {
        "status": "ready",
        "total_entries": len(entries),
        "enabled_count": enabled_count,
        "disabled_count": disabled_count,
        "unknown_status_count": unknown_count,
        "sources": source_counts,
        "entries": entries,
        "note": "Read-only inventory. BatterySense AI does not disable startup apps without user approval.",
    }
