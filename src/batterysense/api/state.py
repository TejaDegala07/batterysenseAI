"""Local persistence helpers for Phase 5 alerts, report history, PDF generation, CSV export, and settings."""

from __future__ import annotations

import csv
import io
import json
import sqlite3
import textwrap
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

import pandas as pd

from batterysense.ml.schemas import json_safe
from batterysense.models import utc_now_iso
from batterysense.preprocessing.pipeline import read_local_telemetry


def filter_alerts_by_preferences(
    alerts: list[dict[str, Any]],
    preferences: dict[str, Any],
) -> list[dict[str, Any]]:
    """Filter generated smart alerts according to persisted user notification toggles."""
    category_to_flag = {
        "battery_level": "notify_low_battery",
        "drain_anomaly": "notify_high_discharge",
        "battery_health": "notify_health_change",
    }
    filtered: list[dict[str, Any]] = []
    for alert in alerts:
        flag = category_to_flag.get(str(alert.get("category", "")))
        if flag is not None and not bool(preferences.get(flag, True)):
            continue
        filtered.append(alert)
    return filtered


class AlertHistoryStore:
    """Persist alert events locally with deduplication and acknowledged-vs-resolved tracking."""

    def __init__(self, state_dir: Path) -> None:
        self.state_dir = state_dir
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.path = self.state_dir / "alerts_state.json"

    def _load(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except Exception:
            return []

    def _save(self, items: list[dict[str, Any]]) -> None:
        self.path.write_text(json.dumps(json_safe(items), indent=2), encoding="utf-8")

    def sync_alerts(self, current_alerts: list[dict[str, Any]]) -> dict[str, Any]:
        """Merge latest live alerts without creating duplicates; mark disappeared ones resolved."""
        stored = self._load()
        now = utc_now_iso()
        current_by_id = {str(a["id"]): a for a in current_alerts if a.get("id")}

        existing_active_by_key: dict[str, dict[str, Any]] = {}
        for item in stored:
            if item.get("state") in {"active", "acknowledged"}:
                existing_active_by_key[str(item["alert_key"])] = item

        # Mark previously active alerts as genuinely resolved if no longer triggered.
        for key, item in list(existing_active_by_key.items()):
            if key not in current_by_id:
                item["state"] = "resolved"
                item["resolved_at"] = now

        # Insert new alerts or refresh existing active/acknowledged alert metadata.
        for key, alert in current_by_id.items():
            if key in existing_active_by_key:
                entry = existing_active_by_key[key]
                entry["title"] = alert.get("title")
                entry["message"] = alert.get("message")
                entry["severity"] = alert.get("severity")
                entry["category"] = alert.get("category")
                entry["last_seen_at"] = now
            else:
                stored.append(
                    {
                        "uid": str(uuid4()),
                        "alert_key": key,
                        "severity": alert.get("severity", "info"),
                        "category": alert.get("category", "general"),
                        "title": alert.get("title", "Alert"),
                        "message": alert.get("message", ""),
                        "evidence": alert.get("evidence", {}),
                        "state": "active",
                        "created_at": alert.get("timestamp") or now,
                        "last_seen_at": now,
                        "acknowledged_at": None,
                        "resolved_at": None,
                    }
                )

        stored.sort(key=lambda item: item.get("last_seen_at") or "", reverse=True)
        stored = stored[:200]
        self._save(stored)
        return self.list_alerts()

    def acknowledge(self, uids: list[str]) -> dict[str, Any]:
        target = set(uids)
        now = utc_now_iso()
        stored = self._load()
        changed = 0
        for item in stored:
            if item.get("uid") in target and item.get("state") == "active":
                item["state"] = "acknowledged"
                item["acknowledged_at"] = now
                changed += 1
        if changed:
            self._save(stored)
        result = self.list_alerts()
        result["acknowledged_count"] = changed
        return result

    def list_alerts(self) -> dict[str, Any]:
        stored = self._load()
        active = [a for a in stored if a.get("state") == "active"]
        acknowledged = [a for a in stored if a.get("state") == "acknowledged"]
        resolved = [a for a in stored if a.get("state") == "resolved"]
        warnings = sum(1 for a in active if a.get("severity") in {"warning", "critical"})
        info = sum(1 for a in active if a.get("severity") == "info")
        return {
            "active_count": len(active),
            "warnings_count": warnings,
            "info_count": info,
            "acknowledged_count_total": len(acknowledged),
            "resolved_count": len(resolved),
            "active_alerts": active + acknowledged,
            "resolved_history": resolved,
        }


class ReportManager:
    """Generate genuine A4 PDF reports with charts locally using matplotlib PdfPages."""

    def __init__(self, reports_dir: Path) -> None:
        self.reports_dir = reports_dir
        self.reports_dir.mkdir(parents=True, exist_ok=True)
        self.manifest_path = self.reports_dir / "reports_history.json"

    def list_reports(self) -> list[dict[str, Any]]:
        if not self.manifest_path.exists():
            return []
        try:
            data = json.loads(self.manifest_path.read_text(encoding="utf-8"))
            if not isinstance(data, list):
                return []
            return [r for r in data if (self.reports_dir / str(r.get("filename", ""))).exists()]
        except Exception:
            return []

    def _save_manifest(self, items: list[dict[str, Any]]) -> None:
        self.manifest_path.write_text(json.dumps(json_safe(items), indent=2), encoding="utf-8")

    def resolve_pdf(self, filename: str) -> Path | None:
        safe_name = Path(filename).name
        if not safe_name.endswith(".pdf"):
            return None
        candidate = (self.reports_dir / safe_name).resolve()
        if not str(candidate).startswith(str(self.reports_dir.resolve())) or not candidate.is_file():
            return None
        return candidate

    def generate_pdf(
        self,
        *,
        latest_scan: dict[str, Any] | None,
        database_path: Path | None,
        start_date: str | None,
        end_date: str | None,
        sections: list[str],
    ) -> dict[str, Any]:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.backends.backend_pdf import PdfPages

        report_id = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S") + "_" + uuid4().hex[:6]
        filename = f"batterysense_report_{report_id}.pdf"
        output_path = self.reports_dir / filename

        snap = (latest_scan or {}).get("snapshot_summary", {})
        health = (latest_scan or {}).get("battery_health", {}).get("current_health", {})
        runtime = (latest_scan or {}).get("runtime_prediction", {})
        apps = (latest_scan or {}).get("application_analysis", {}).get("top_applications", [])
        recs = (latest_scan or {}).get("recommendations", {}).get("recommendations", [])
        alerts = (latest_scan or {}).get("smart_alerts", {}).get("alerts", [])

        # Pull genuine historical records for the selected date range.
        b_df = pd.DataFrame()
        s_df = pd.DataFrame()
        history_summary = "No local database history available for this period."
        if database_path is not None and database_path.exists():
            raw = read_local_telemetry(database_path)
            b_raw = raw.get("battery_readings", pd.DataFrame()).copy()
            s_raw = raw.get("system_readings", pd.DataFrame()).copy()

            def _filter_range(frame: pd.DataFrame) -> pd.DataFrame:
                if frame.empty or "recorded_at" not in frame.columns:
                    return frame.iloc[0:0].copy()
                frame = frame.copy()
                frame["ts"] = pd.to_datetime(frame["recorded_at"], errors="coerce", utc=True)
                frame = frame.dropna(subset=["ts"]).sort_values("ts")
                if start_date:
                    s_ts = pd.to_datetime(start_date, errors="coerce", utc=True)
                    if pd.notna(s_ts):
                        frame = frame.loc[frame["ts"] >= s_ts]
                if end_date:
                    e_ts = pd.to_datetime(end_date, errors="coerce", utc=True)
                    if pd.notna(e_ts):
                        frame = frame.loc[frame["ts"] <= e_ts + pd.Timedelta(days=1)]
                return frame

            b_df = _filter_range(b_raw)
            s_df = _filter_range(s_raw)
            if not b_df.empty:
                pct = pd.to_numeric(b_df["percent"], errors="coerce").dropna()
                avg_pct = f"{pct.mean():.1f}%" if not pct.empty else "Not available"
                min_pct = f"{pct.min():.1f}%" if not pct.empty else "Not available"
                max_pct = f"{pct.max():.1f}%" if not pct.empty else "Not available"
                history_summary = (
                    f"Samples in period: {len(b_df)} | Charge min/avg/max: "
                    f"{min_pct} / {avg_pct} / {max_pct}"
                )

        selected = set(sections) or {"health", "runtime", "apps", "recommendations", "alerts"}
        lines: list[tuple[str, str]] = [
            ("heading", "BatterySense AI — Battery Analysis Report"),
            ("meta", f"Generated (UTC): {utc_now_iso()}  |  Period: {start_date or 'All'} to {end_date or 'All'}"),
            ("meta", history_summary),
            ("rule", ""),
        ]

        if "health" in selected:
            h_pct = health.get("health_percent")
            h_src = health.get("source", "unavailable")
            lines.append(("section", "1. Battery Health (Measured Capacity Ratio)"))
            lines.append(("body", f"Health: {f'{h_pct:.1f}%' if h_pct is not None else 'Not available'}  [Source: {h_src}]"))
            lines.append(("body", f"Design Capacity: {health.get('design_capacity_mwh') or 'Not available'} mWh  |  Full Charge Capacity: {health.get('full_charge_capacity_mwh') or 'Not available'} mWh"))
            lines.append(("body", f"Cycle Count: {health.get('cycle_count') if health.get('cycle_count') is not None else 'Not available'}  |  Thermal Zone: {snap.get('thermal_zone_celsius') if snap.get('thermal_zone_celsius') is not None else 'Not available'}"))
            lines.append(("spacer", ""))

        if "runtime" in selected:
            lines.append(("section", "2. Battery Runtime & Power State"))
            lines.append(("body", f"Current Charge: {snap.get('battery_percent') if snap.get('battery_percent') is not None else 'Not available'}%  |  Plugged in: {snap.get('plugged')}"))
            lines.append(("body", f"Runtime: {runtime.get('formatted') or 'Not available'}  [Source: {runtime.get('source', 'unavailable')}, Confidence: {runtime.get('confidence', 'none')}]"))
            lines.append(("body", f"Note: {runtime.get('reason', 'No runtime data available.')}"))
            lines.append(("spacer", ""))

        if "apps" in selected:
            lines.append(("section", "3. Top Application Activity (Not Direct Wattage)"))
            if apps:
                for app in apps[:8]:
                    cpu = f"{app['cpu_percent_sum']:.1f}%" if app.get("cpu_percent_sum") is not None else "N/A"
                    lines.append(("body", f"- {app.get('name')}: CPU {cpu}, RAM {app.get('memory_rss_mb', 0):.0f} MB, Impact: {app.get('impact_level')}"))
            else:
                lines.append(("body", "No application snapshot available."))
            lines.append(("spacer", ""))

        if "recommendations" in selected:
            lines.append(("section", "4. AI Recommendations (Read-Only)"))
            if recs:
                for rec in recs[:6]:
                    lines.append(("body", f"- [{rec.get('priority', '').upper()}] {rec.get('title')} (confidence: {rec.get('confidence')})"))
                    lines.append(("body", f"  Action: {rec.get('suggested_action')}"))
            else:
                lines.append(("body", "No optimization recommendations triggered for the current snapshot."))
            lines.append(("spacer", ""))

        if "alerts" in selected:
            lines.append(("section", "5. Notable Battery Alerts"))
            if alerts:
                for alert in alerts[:6]:
                    lines.append(("body", f"- [{alert.get('severity', '').upper()}] {alert.get('title')}: {alert.get('message')}"))
            else:
                lines.append(("body", "No active alerts."))

        lines.append(("spacer", ""))
        lines.append(("meta", "Disclaimer: Measured values, ML predictions, provisional estimates, and heuristic estimates are explicitly labelled. CPU/RAM usage is not directly measured wattage."))

        charts_included = 0
        with PdfPages(output_path) as pdf:
            # Page 1+: Structured summary report
            fig = plt.figure(figsize=(8.27, 11.69))
            fig.patch.set_facecolor("white")
            y = 0.94

            def new_page():
                nonlocal fig, y
                pdf.savefig(fig)
                plt.close(fig)
                fig = plt.figure(figsize=(8.27, 11.69))
                fig.patch.set_facecolor("white")
                y = 0.94

            for kind, text in lines:
                if y < 0.08:
                    new_page()
                if kind == "heading":
                    fig.text(0.07, y, text, fontsize=17, fontweight="bold", color="#12232e")
                    y -= 0.032
                elif kind == "meta":
                    for wrapped in textwrap.wrap(text, width=105):
                        fig.text(0.07, y, wrapped, fontsize=8.5, color="#5b6d75")
                        y -= 0.018
                elif kind == "rule":
                    y -= 0.008
                    fig.add_artist(plt.Line2D([0.07, 0.93], [y, y], color="#00896b", linewidth=1.5))
                    y -= 0.025
                elif kind == "section":
                    fig.text(0.07, y, text, fontsize=11.5, fontweight="bold", color="#00896b")
                    y -= 0.024
                elif kind == "spacer":
                    y -= 0.014
                else:
                    for wrapped in textwrap.wrap(text, width=96):
                        if y < 0.08:
                            new_page()
                        fig.text(0.08, y, wrapped, fontsize=9.2, color="#12232e")
                        y -= 0.020
            pdf.savefig(fig)
            plt.close(fig)

            # Visual Charts Page (only plotted from genuine local SQLite data — never fabricated).
            has_charge = not b_df.empty and pd.to_numeric(b_df["percent"], errors="coerce").notna().sum() >= 2
            has_util = not s_df.empty and (
                pd.to_numeric(s_df.get("cpu_percent"), errors="coerce").notna().sum() >= 2
                or pd.to_numeric(s_df.get("memory_percent"), errors="coerce").notna().sum() >= 2
            )
            has_cap = bool(health.get("design_capacity_mwh") and health.get("full_charge_capacity_mwh"))

            if has_charge or has_util or has_cap:
                chart_fig, axes = plt.subplots(3, 1, figsize=(8.27, 11.69))
                chart_fig.patch.set_facecolor("white")
                chart_fig.suptitle("BatterySense AI — Telemetry Charts", fontsize=15, fontweight="bold", color="#12232e", y=0.96)

                # 1. Charge History
                ax0 = axes[0]
                if has_charge:
                    pct_series = pd.to_numeric(b_df["percent"], errors="coerce")
                    valid_mask = pct_series.notna()
                    ax0.plot(b_df.loc[valid_mask, "ts"], pct_series.loc[valid_mask], color="#00896b", linewidth=2)
                    ax0.fill_between(b_df.loc[valid_mask, "ts"], pct_series.loc[valid_mask], color="#00896b", alpha=0.15)
                    ax0.set_ylim(0, 105)
                    charts_included += 1
                else:
                    ax0.text(0.5, 0.5, "Insufficient charge history for chart", ha="center", va="center", color="#5b6d75")
                ax0.set_title("Battery Charge History (%)", fontsize=11, fontweight="bold", color="#12232e", loc="left")
                ax0.set_ylabel("Charge (%)")
                ax0.grid(True, linestyle="--", alpha=0.35)

                # 2. System Utilization
                ax1 = axes[1]
                if has_util:
                    cpu_s = pd.to_numeric(s_df.get("cpu_percent"), errors="coerce")
                    ram_s = pd.to_numeric(s_df.get("memory_percent"), errors="coerce")
                    if cpu_s.notna().sum() >= 2:
                        ax1.plot(s_df.loc[cpu_s.notna(), "ts"], cpu_s.dropna(), label="CPU %", color="#2563eb", linewidth=1.8)
                    if ram_s.notna().sum() >= 2:
                        ax1.plot(s_df.loc[ram_s.notna(), "ts"], ram_s.dropna(), label="RAM %", color="#7c3aed", linewidth=1.8)
                    ax1.set_ylim(0, 105)
                    ax1.legend(loc="upper right", fontsize=8.5)
                    charts_included += 1
                else:
                    ax1.text(0.5, 0.5, "Insufficient system utilization history for chart", ha="center", va="center", color="#5b6d75")
                ax1.set_title("System Utilization (%)", fontsize=11, fontweight="bold", color="#12232e", loc="left")
                ax1.set_ylabel("Utilization (%)")
                ax1.grid(True, linestyle="--", alpha=0.35)

                # 3. Design vs Full Charge Capacity
                ax2 = axes[2]
                if has_cap:
                    labels = ["Design Capacity", "Full Charge Capacity"]
                    vals = [int(health["design_capacity_mwh"]), int(health["full_charge_capacity_mwh"])]
                    bars = ax2.bar(labels, vals, color=["#94a3b8", "#00896b"], width=0.45)
                    for bar, val in zip(bars, vals):
                        ax2.text(bar.get_x() + bar.get_width() / 2, val + max(vals) * 0.02, f"{val:,} mWh", ha="center", fontsize=9, fontweight="bold")
                    ax2.set_ylim(0, max(vals) * 1.18)
                    charts_included += 1
                else:
                    ax2.text(0.5, 0.5, "Capacity data not exposed by firmware", ha="center", va="center", color="#5b6d75")
                ax2.set_title("Battery Capacity Comparison (mWh)", fontsize=11, fontweight="bold", color="#12232e", loc="left")
                ax2.set_ylabel("mWh")
                ax2.grid(True, axis="y", linestyle="--", alpha=0.35)

                chart_fig.tight_layout(rect=[0.04, 0.04, 0.96, 0.93])
                pdf.savefig(chart_fig)
                plt.close(chart_fig)

        entry = {
            "id": report_id,
            "filename": filename,
            "created_at": utc_now_iso(),
            "start_date": start_date,
            "end_date": end_date,
            "sections": sorted(selected),
            "charts_included": charts_included,
            "size_bytes": output_path.stat().st_size,
        }
        history = self.list_reports()
        history.insert(0, entry)
        self._save_manifest(history[:50])
        return entry


def export_telemetry_csv(database_path: Path | None) -> str:
    """Export paired battery + system SQLite telemetry as a downloadable CSV string."""
    output = io.StringIO()
    if database_path is None or not database_path.exists():
        writer = csv.writer(output)
        writer.writerow(["note"])
        writer.writerow(["No local database available"])
        return output.getvalue()

    raw = read_local_telemetry(database_path)
    batteries = raw.get("battery_readings", pd.DataFrame()).copy()
    systems = raw.get("system_readings", pd.DataFrame()).copy()

    if batteries.empty:
        writer = csv.writer(output)
        writer.writerow(["note"])
        writer.writerow(["No battery readings available"])
        return output.getvalue()

    if "sample_id" in batteries.columns and "sample_id" in systems.columns and not systems.empty:
        sys_cols = [
            col for col in (
                "sample_id",
                "cpu_percent",
                "memory_percent",
                "memory_used_bytes",
                "memory_total_bytes",
                "thermal_zone_celsius",
                "screen_brightness_percent",
                "power_mode",
                "uptime_seconds",
            )
            if col in systems.columns
        ]
        sys_verified = systems[sys_cols].dropna(subset=["sample_id"]).drop_duplicates(subset=["sample_id"], keep="last")
        merged = batteries.merge(sys_verified, on="sample_id", how="left")
    else:
        merged = batteries

    if "recorded_at" in merged.columns:
        merged = merged.sort_values("recorded_at", kind="stable")

    merged.to_csv(output, index=False)
    return output.getvalue()


class UISettingsStore:
    """Persist user preferences locally, aligned with BatterySense config defaults."""

    DEFAULTS: dict[str, Any] = {
        "sampling_interval_seconds": 30,
        "background_monitoring": False,
        "discharge_endpoint_percent": 5.0,
        "auto_retrain": True,
        "retention_days": 90,
        "notify_low_battery": True,
        "notify_high_discharge": True,
        "notify_health_change": False,
    }

    def __init__(self, state_dir: Path, *, defaults: dict[str, Any] | None = None) -> None:
        self.state_dir = state_dir
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.path = self.state_dir / "ui_settings.json"
        self.defaults = dict(self.DEFAULTS)
        if defaults:
            for key in self.DEFAULTS:
                if key in defaults and defaults[key] is not None:
                    self.defaults[key] = defaults[key]

    def load(self) -> dict[str, Any]:
        merged = dict(self.defaults)
        if self.path.exists():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    merged.update({k: v for k, v in raw.items() if k in self.DEFAULTS})
            except Exception:
                pass
        return merged

    def save(self, updates: dict[str, Any]) -> dict[str, Any]:
        current = self.load()
        if "sampling_interval_seconds" in updates:
            val = int(updates["sampling_interval_seconds"])
            if val < 5 or val > 3600:
                raise ValueError("sampling_interval_seconds must be between 5 and 3600")
            current["sampling_interval_seconds"] = val
        if "discharge_endpoint_percent" in updates:
            val = float(updates["discharge_endpoint_percent"])
            if not 0.0 <= val <= 50.0:
                raise ValueError("discharge_endpoint_percent must be between 0 and 50")
            current["discharge_endpoint_percent"] = val
        if "retention_days" in updates:
            val = int(updates["retention_days"])
            if val < 1 or val > 3650:
                raise ValueError("retention_days must be between 1 and 3650")
            current["retention_days"] = val
        for bool_key in (
            "background_monitoring",
            "auto_retrain",
            "notify_low_battery",
            "notify_high_discharge",
            "notify_health_change",
        ):
            if bool_key in updates:
                current[bool_key] = bool(updates[bool_key])
        self.path.write_text(json.dumps(current, indent=2), encoding="utf-8")
        return current
