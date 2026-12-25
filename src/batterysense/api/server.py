"""Local-only HTTP API bridge serving Phase 1–4 telemetry, history, ML, and advisory data."""

from __future__ import annotations

import argparse
import json
import logging
import mimetypes
import threading
from datetime import datetime, timedelta, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import pandas as pd

from batterysense.api.state import (
    AlertHistoryStore,
    ReportManager,
    UISettingsStore,
    export_telemetry_csv,
    filter_alerts_by_preferences,
)
from batterysense.collectors.facade import TelemetryCollector
from batterysense.config import Settings, user_data_dir
from batterysense.database.repository import SQLiteRepository
from batterysense.ml.schemas import default_model_dir, json_safe
from batterysense.ml.service import snapshot_to_features
from batterysense.models import utc_now_iso
from batterysense.monitoring.service import MonitoringService
from batterysense.preprocessing.pipeline import load_and_process, read_local_telemetry
from batterysense.recommendations.safety import (
    classify_process,
    classify_startup_app,
    is_protected_process,
    is_protected_startup,
)
from batterysense.recommendations.service import BatterySenseAdvisorService
from batterysense.recommendations.whatif import simulate_what_if

logger = logging.getLogger(__name__)

_RANGE_HOURS: dict[str, int] = {
    "8h": 8,
    "24h": 24,
    "7d": 24 * 7,
    "30d": 24 * 30,
}


def build_history_payload(database_path: Path | str, range_key: str = "24h") -> dict[str, Any]:
    """Build genuine, read-only historical chart series from local SQLite telemetry."""
    hours = _RANGE_HOURS.get(range_key, 24)
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    raw = read_local_telemetry(database_path)
    batteries = raw.get("battery_readings", pd.DataFrame()).copy()
    systems = raw.get("system_readings", pd.DataFrame()).copy()

    charge_history: list[dict[str, Any]] = []
    capacity_history: list[dict[str, Any]] = []
    daily_sessions: list[dict[str, Any]] = []
    charging_habits: dict[str, Any] = {
        "status": "insufficient_data",
        "typical_charge_range": None,
        "charging_pattern": None,
        "charging_frequency": None,
        "observation_count": 0,
    }

    if not batteries.empty and "recorded_at" in batteries.columns:
        batteries["ts"] = pd.to_datetime(batteries["recorded_at"], errors="coerce", utc=True)
        batteries = batteries.dropna(subset=["ts"]).sort_values("ts").reset_index(drop=True)

        # Charge history for requested window
        win = batteries.loc[batteries["ts"] >= cutoff]
        for _, row in win.iterrows():
            pct = pd.to_numeric(row.get("percent"), errors="coerce")
            if pd.isna(pct):
                continue
            plugged_raw = row.get("plugged")
            plugged = None if pd.isna(plugged_raw) else bool(int(plugged_raw))
            charge_history.append(
                {
                    "timestamp": row["ts"].isoformat(),
                    "percent": round(float(pct), 2),
                    "plugged": plugged,
                }
            )

        # Capacity trend across all valid historical records
        cap_rows = batteries.copy()
        cap_rows["design"] = pd.to_numeric(cap_rows.get("design_capacity_mwh"), errors="coerce")
        cap_rows["full"] = pd.to_numeric(cap_rows.get("full_charge_capacity_mwh"), errors="coerce")
        cap_rows = cap_rows.dropna(subset=["full"])
        for _, row in cap_rows.iterrows():
            design_val = None if pd.isna(row["design"]) else int(row["design"])
            full_val = int(row["full"])
            health_val = (
                round(full_val / design_val * 100.0, 2)
                if design_val and design_val > 0
                else None
            )
            capacity_history.append(
                {
                    "timestamp": row["ts"].isoformat(),
                    "design_capacity_mwh": design_val,
                    "full_charge_capacity_mwh": full_val,
                    "health_percent": health_val,
                }
            )

        # Charging vs discharging daily duration (only from valid consecutive gaps <= 15 min)
        if "plugged" in batteries.columns and len(batteries) >= 2:
            b_win = batteries.loc[batteries["ts"] >= (datetime.now(timezone.utc) - timedelta(days=7))].copy()
            if len(b_win) >= 2:
                b_win["dt_hours"] = b_win["ts"].diff().dt.total_seconds() / 3600.0
                b_win["prev_plugged"] = b_win["plugged"].shift()
                valid_steps = b_win.loc[
                    b_win["dt_hours"].notna()
                    & (b_win["dt_hours"] > 0)
                    & (b_win["dt_hours"] <= 0.25)
                    & b_win["prev_plugged"].notna()
                ].copy()
                if not valid_steps.empty:
                    valid_steps["day"] = valid_steps["ts"].dt.strftime("%Y-%m-%d")
                    for day, grp in valid_steps.groupby("day"):
                        chg = float(grp.loc[grp["prev_plugged"].astype(int) == 1, "dt_hours"].sum())
                        dis = float(grp.loc[grp["prev_plugged"].astype(int) == 0, "dt_hours"].sum())
                        daily_sessions.append(
                            {
                                "date": str(day),
                                "charging_hours": round(chg, 2),
                                "discharging_hours": round(dis, 2),
                            }
                        )

        # Charging habits (only when enough observations exist)
        pct_all = pd.to_numeric(batteries.get("percent"), errors="coerce").dropna()
        if len(pct_all) >= 5:
            p10 = round(float(pct_all.quantile(0.10)), 0)
            p90 = round(float(pct_all.quantile(0.90)), 0)
            deep_ratio = float((pct_all < 20.0).mean())
            high_ratio = float((pct_all > 90.0).mean())
            if deep_ratio < 0.15 and high_ratio < 0.45:
                pattern = "Mostly partial charges observed, which is generally battery-friendly."
            elif high_ratio >= 0.6:
                pattern = "Frequently observed near full charge (90%+); consider a charge limit if supported."
            else:
                pattern = "Mixed charge range observed across recent samples."

            span_days = max(
                (batteries["ts"].iloc[-1] - batteries["ts"].iloc[0]).total_seconds() / 86400.0,
                0.0,
            )
            freq_label = (
                f"{len(pct_all)} observations recorded over {span_days:.1f} days."
                if span_days >= 0.5
                else f"{len(pct_all)} observations recorded in the current day."
            )
            charging_habits = {
                "status": "ready",
                "typical_charge_range": f"{int(p10)}% to {int(p90)}%",
                "charging_pattern": pattern,
                "charging_frequency": freq_label,
                "observation_count": int(len(pct_all)),
            }
        else:
            charging_habits["observation_count"] = int(len(pct_all))

    system_utilization: list[dict[str, Any]] = []
    if not systems.empty and "recorded_at" in systems.columns:
        systems["ts"] = pd.to_datetime(systems["recorded_at"], errors="coerce", utc=True)
        systems = systems.dropna(subset=["ts"]).sort_values("ts")
        s_win = systems.loc[systems["ts"] >= cutoff]
        for _, row in s_win.iterrows():
            cpu = pd.to_numeric(row.get("cpu_percent"), errors="coerce")
            mem = pd.to_numeric(row.get("memory_percent"), errors="coerce")
            if pd.isna(cpu) and pd.isna(mem):
                continue
            system_utilization.append(
                {
                    "timestamp": row["ts"].isoformat(),
                    "cpu_percent": None if pd.isna(cpu) else round(float(cpu), 1),
                    "memory_percent": None if pd.isna(mem) else round(float(mem), 1),
                }
            )

    return json_safe(
        {
            "range": range_key if range_key in _RANGE_HOURS else "24h",
            "charge_history": charge_history,
            "system_utilization": system_utilization,
            "capacity_history": capacity_history,
            "daily_sessions": daily_sessions,
            "charging_habits": charging_habits,
            "counts": {
                "battery_rows": int(len(batteries)),
                "system_rows": int(len(systems)),
            },
        }
    )


def enrich_advisor_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Attach safe process/startup classifications for the React tables."""
    apps_section = payload.get("application_analysis", {})
    for list_key in ("top_applications", "top_background_applications", "excessive_activity_candidates"):
        for app in apps_section.get(list_key, []):
            name = app.get("name")
            app["classification"] = classify_process(name)
            app["is_protected"] = is_protected_process(name)
            if app["is_protected"]:
                app["suggested_action"] = "Keep running (system / security / driver)"
            elif app.get("impact_level") == "high":
                app["suggested_action"] = "Review and close unused tabs or tasks"
            elif app.get("impact_level") == "moderate":
                app["suggested_action"] = "Close if not actively used"
            elif app.get("is_background") is True:
                app["suggested_action"] = "Review background activity"
            else:
                app["suggested_action"] = "Keep running"

    startup_section = payload.get("startup_analysis", {})
    protected_count = 0
    review_count = 0
    for entry in startup_section.get("entries", []):
        name = entry.get("name")
        source = entry.get("source")
        classification = classify_startup_app(name, source)
        protected = is_protected_startup(name, source)
        entry["classification"] = classification
        entry["is_protected"] = protected
        if protected:
            protected_count += 1
            entry["category_label"] = classification.replace("_", " ").title()
            entry["recommended_action"] = "Keep enabled"
        elif entry.get("enabled") is False:
            entry["category_label"] = "Optional" if classification == "review_optional" else "Application"
            entry["recommended_action"] = "Disabled"
        elif classification == "review_optional":
            review_count += 1
            entry["category_label"] = "Optional App"
            entry["recommended_action"] = "Review"
        else:
            review_count += 1
            entry["category_label"] = "User App"
            entry["recommended_action"] = "User preference"

    startup_section["protected_count"] = protected_count
    startup_section["review_candidates_count"] = review_count
    return payload


class BatterySenseBridge:
    """Thread-safe coordinator shared by the local HTTP API server."""

    def __init__(
        self,
        *,
        settings: Settings | None = None,
        database_path: Path | None = None,
        model_dir: Path | None = None,
        state_dir: Path | None = None,
        persist_scans: bool = True,
    ) -> None:
        self.settings = settings or Settings.load()
        self.database_path = database_path or self.settings.database_path
        self.model_dir = model_dir or default_model_dir()
        self.state_dir = state_dir or (self.database_path.parent if self.database_path else user_data_dir())
        self.persist_scans = persist_scans
        self._lock = threading.Lock()
        self._latest_scan: dict[str, Any] | None = None
        self._latest_features: dict[str, Any] = {}
        self._collector = TelemetryCollector(static_refresh_seconds=self.settings.static_refresh_seconds)
        self._advisor = BatterySenseAdvisorService(model_dir=self.model_dir)
        self.alerts_store = AlertHistoryStore(self.state_dir)
        self.report_manager = ReportManager(self.state_dir / "reports")
        self.settings_store = UISettingsStore(
            self.state_dir,
            defaults={
                "sampling_interval_seconds": self.settings.interval_seconds,
                "discharge_endpoint_percent": self.settings.discharge_endpoint_percent,
                "auto_retrain": self.settings.auto_retrain,
                "retention_days": self.settings.retention_days,
            },
        )
        self._repository: SQLiteRepository | None = None
        self._monitor: MonitoringService | None = None
        if self.database_path is not None and self.persist_scans:
            try:
                self._repository = SQLiteRepository(self.database_path)
            except Exception as exc:
                logger.warning("Could not initialize SQLite repository at %s: %s", self.database_path, exc)
        # Auto-resume background monitoring if the user previously enabled it.
        saved_ui = self.settings_store.load()
        if saved_ui.get("background_monitoring") and self._repository is not None:
            self._start_or_update_monitor(saved_ui)

    def _start_or_update_monitor(self, saved: dict[str, Any]) -> None:
        if self._repository is None:
            return
        if self._monitor is None or self._monitor.state.value == "stopped":
            self._monitor = MonitoringService(
                collector=TelemetryCollector(self.settings.static_refresh_seconds),
                repository=self._repository,
                interval_seconds=max(5, int(saved["sampling_interval_seconds"])),
                retention_days=int(saved["retention_days"]),
            )
            self._monitor.start()
        else:
            self._monitor.interval_seconds = max(5, int(saved["sampling_interval_seconds"]))
            self._monitor.retention_days = int(saved["retention_days"])
            self._monitor.resume()

    def close(self) -> None:
        """Stop any running background monitoring worker cleanly on shutdown."""
        if self._monitor is not None:
            self._monitor.stop(timeout=5.0)

    def health(self) -> dict[str, Any]:
        db_exists = bool(self.database_path and self.database_path.exists())
        return {
            "status": "ok",
            "local_only": True,
            "database_available": db_exists,
            "has_cached_scan": self._latest_scan is not None,
            "background_monitoring_active": bool(
                self._monitor is not None and self._monitor.state.value == "running"
            ),
            "timestamp": utc_now_iso(),
        }

    def get_latest(self, range_key: str = "24h") -> dict[str, Any]:
        history = (
            build_history_payload(self.database_path, range_key)
            if self.database_path is not None and self.database_path.exists()
            else build_history_payload(Path("__missing__"), range_key)
        )
        return {
            "latest_scan": self._latest_scan,
            "history": history,
            "alerts_state": self.alerts_store.list_alerts(),
            "settings": self.settings_store.load(),
        }

    def run_scan(self, *, range_key: str = "24h", persist: bool = True) -> dict[str, Any]:
        """Execute the one-click BatterySense workflow and return enriched JSON."""
        with self._lock:
            ui_cfg = self.settings_store.load()
            endpoint = float(ui_cfg.get("discharge_endpoint_percent", self.settings.discharge_endpoint_percent))
            auto_retrain = bool(ui_cfg.get("auto_retrain", self.settings.auto_retrain))

            snapshot = self._collector.collect()
            if persist and self._repository is not None:
                try:
                    self._repository.record_snapshot(snapshot)
                except Exception as exc:
                    logger.warning("Failed to persist snapshot: %s", exc)

            history_result = None
            if self.database_path is not None and self.database_path.exists():
                try:
                    history_result = load_and_process(
                        self.database_path,
                        endpoint_percent=endpoint,
                        min_partial_soc_drop_percent=self.settings.min_partial_soc_drop_percent,
                    )
                except Exception as exc:
                    logger.warning("Failed to preprocess local history: %s", exc)

            payload = self._advisor.advise_snapshot(
                snapshot,
                history=history_result,
                endpoint_percent=endpoint,
                auto_retrain=auto_retrain,
                min_new_rows_for_retrain=self.settings.min_new_rows_for_retrain,
                top_n_apps=50,
            )
            payload = enrich_advisor_payload(payload)
            self._latest_scan = payload
            self._latest_features = snapshot_to_features(snapshot, history=history_result)

            # Filter alerts according to saved notification preferences before syncing.
            raw_alerts = payload.get("smart_alerts", {}).get("alerts", [])
            filtered_alerts = filter_alerts_by_preferences(raw_alerts, ui_cfg)
            payload["smart_alerts"] = {
                "total_alerts": len(filtered_alerts),
                "alerts": filtered_alerts,
            }
            alerts_state = self.alerts_store.sync_alerts(filtered_alerts)

            history = (
                build_history_payload(self.database_path, range_key)
                if self.database_path is not None and self.database_path.exists()
                else build_history_payload(Path("__missing__"), range_key)
            )
            return json_safe(
                {
                    "latest_scan": payload,
                    "history": history,
                    "alerts_state": alerts_state,
                    "settings": ui_cfg,
                }
            )

    def run_what_if(self, body: dict[str, Any]) -> dict[str, Any]:
        """Run interactive what-if simulation without modifying real Windows settings."""
        if self._latest_scan is None:
            return {
                "status": "insufficient_data",
                "source": "unavailable",
                "confidence": "none",
                "reason": "Run 'Analyse My Battery' first to establish a real baseline reading.",
            }
        ui_cfg = self.settings_store.load()
        endpoint = float(ui_cfg.get("discharge_endpoint_percent", self.settings.discharge_endpoint_percent))
        features = dict(self._latest_features or self._latest_scan.get("snapshot_summary", {}))
        base_runtime = self._latest_scan.get("runtime_prediction", {})
        target_brightness = body.get("target_brightness_percent")
        target_power_mode = body.get("target_power_mode")
        include_apps = bool(body.get("include_running_apps", True))

        # When user toggles off running non-essential apps, estimate CPU reduction from top user apps.
        cpu_reduction = 0.0
        bg_reduction = 0
        if not include_apps:
            for app in self._latest_scan.get("application_analysis", {}).get("top_applications", []):
                if not app.get("is_protected") and (app.get("cpu_percent_sum") or 0.0) >= 3.0:
                    cpu_reduction += float(app.get("cpu_percent_sum") or 0.0)
                    if app.get("is_background") is True:
                        bg_reduction += int(app.get("process_count") or 1)
            cpu_reduction = min(cpu_reduction, 50.0)

        return simulate_what_if(
            features,
            baseline_runtime=base_runtime,
            scenario_name="custom_scenario",
            description="Custom interactive scenario",
            target_brightness_percent=int(target_brightness) if target_brightness is not None else None,
            target_power_mode=str(target_power_mode) if target_power_mode else None,
            cpu_reduction_percent=cpu_reduction,
            background_process_reduction=bg_reduction,
            runtime_bundle=self._advisor.ml_service._runtime_bundle,
            endpoint_percent=endpoint,
        )

    def apply_settings(self, updates: dict[str, Any]) -> dict[str, Any]:
        """Persist settings locally and apply live monitoring changes immediately."""
        saved = self.settings_store.save(updates)
        if self._repository is not None:
            if saved["background_monitoring"]:
                self._start_or_update_monitor(saved)
            elif self._monitor is not None:
                self._monitor.stop(timeout=2.0)
        return {
            "settings": saved,
            "background_monitoring_active": bool(
                self._monitor is not None and self._monitor.state.value == "running"
            ),
        }


def create_server(
    bridge: BatterySenseBridge,
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
    static_dir: Path | None = None,
    auth_token: str | None = None,
) -> ThreadingHTTPServer:
    """Create a local-only ThreadingHTTPServer wrapping BatterySenseBridge.

    When ``auth_token`` is supplied (desktop mode), every ``/api/*`` request other than
    ``/api/health`` must carry a matching ``X-BatterySense-Token`` header or ``token``
    query parameter (used for direct browser downloads).
    """

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            logger.debug("API %s - %s", self.address_string(), fmt % args)

        def _is_authorized(self, parsed_path: str, qs: dict[str, list[str]]) -> bool:
            if not auth_token or not parsed_path.startswith("/api/") or parsed_path == "/api/health":
                return True
            header_tok = self.headers.get("X-BatterySense-Token", "")
            query_tok = qs.get("token", [""])[0]
            return header_tok == auth_token or query_tok == auth_token

        def _send_cors(self) -> None:
            origin = self.headers.get("Origin", "")
            if origin.startswith("http://localhost:") or origin.startswith("http://127.0.0.1:"):
                self.send_header("Access-Control-Allow-Origin", origin)
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type, X-BatterySense-Token")

        def _send_json(self, status: int, body: dict[str, Any]) -> None:
            data = json.dumps(json_safe(body)).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self._send_cors()
            self.end_headers()
            self.wfile.write(data)

        def _read_json_body(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0") or 0)
            if length <= 0:
                return {}
            raw = self.rfile.read(length).decode("utf-8")
            parsed_body = json.loads(raw)
            return parsed_body if isinstance(parsed_body, dict) else {}

        def _send_bytes(self, status: int, data: bytes, content_type: str, download_name: str | None = None) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            if download_name:
                self.send_header("Content-Disposition", f'attachment; filename="{download_name}"')
            self._send_cors()
            self.end_headers()
            self.wfile.write(data)

        def do_OPTIONS(self) -> None:  # noqa: N802
            self.send_response(HTTPStatus.NO_CONTENT)
            self._send_cors()
            self.end_headers()

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            qs = parse_qs(parsed.query)
            range_key = qs.get("range", ["24h"])[0]

            if not self._is_authorized(parsed.path, qs):
                self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "Unauthorized local API request"})
                return

            if parsed.path == "/api/health":
                self._send_json(HTTPStatus.OK, bridge.health())
                return
            if parsed.path == "/api/dashboard/latest":
                self._send_json(HTTPStatus.OK, bridge.get_latest(range_key))
                return
            if parsed.path == "/api/history":
                history = (
                    build_history_payload(bridge.database_path, range_key)
                    if bridge.database_path is not None and bridge.database_path.exists()
                    else build_history_payload(Path("__missing__"), range_key)
                )
                self._send_json(HTTPStatus.OK, history)
                return
            if parsed.path == "/api/alerts":
                self._send_json(HTTPStatus.OK, bridge.alerts_store.list_alerts())
                return
            if parsed.path == "/api/reports":
                self._send_json(HTTPStatus.OK, {"reports": bridge.report_manager.list_reports()})
                return
            if parsed.path.startswith("/api/reports/download/"):
                fname = parsed.path.removeprefix("/api/reports/download/")
                pdf_path = bridge.report_manager.resolve_pdf(fname)
                if pdf_path is None:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Report not found"})
                    return
                self._send_bytes(
                    HTTPStatus.OK,
                    pdf_path.read_bytes(),
                    "application/pdf",
                    download_name=pdf_path.name,
                )
                return
            if parsed.path == "/api/settings":
                self._send_json(HTTPStatus.OK, {"settings": bridge.settings_store.load()})
                return
            if parsed.path == "/api/export/csv":
                csv_text = export_telemetry_csv(bridge.database_path)
                self._send_bytes(
                    HTTPStatus.OK,
                    csv_text.encode("utf-8"),
                    "text/csv; charset=utf-8",
                    download_name="batterysense_telemetry.csv",
                )
                return

            if static_dir is not None and static_dir.exists():
                rel = parsed.path.lstrip("/") or "index.html"
                candidate = (static_dir / rel).resolve()
                if str(candidate).startswith(str(static_dir.resolve())) and candidate.is_file():
                    mime, _ = mimetypes.guess_type(str(candidate))
                    raw = candidate.read_bytes()
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", mime or "application/octet-stream")
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                    return
                index_file = static_dir / "index.html"
                if index_file.is_file() and not parsed.path.startswith("/api/"):
                    raw = index_file.read_bytes()
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                    return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown endpoint: {parsed.path}"})

        def do_POST(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            qs = parse_qs(parsed.query)
            range_key = qs.get("range", ["24h"])[0]
            if not self._is_authorized(parsed.path, qs):
                self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "Unauthorized local API request"})
                return
            try:
                if parsed.path == "/api/scan":
                    result = bridge.run_scan(range_key=range_key)
                    self._send_json(HTTPStatus.OK, result)
                    return
                if parsed.path == "/api/what-if":
                    body = self._read_json_body()
                    self._send_json(HTTPStatus.OK, bridge.run_what_if(body))
                    return
                if parsed.path == "/api/alerts/acknowledge":
                    body = self._read_json_body()
                    uids = body.get("uids", [])
                    if not isinstance(uids, list):
                        self._send_json(HTTPStatus.BAD_REQUEST, {"error": "uids must be a list"})
                        return
                    self._send_json(HTTPStatus.OK, bridge.alerts_store.acknowledge([str(u) for u in uids]))
                    return
                if parsed.path == "/api/reports/generate":
                    body = self._read_json_body()
                    entry = bridge.report_manager.generate_pdf(
                        latest_scan=bridge._latest_scan,
                        database_path=bridge.database_path,
                        start_date=body.get("start_date"),
                        end_date=body.get("end_date"),
                        sections=list(body.get("sections", [])),
                    )
                    self._send_json(
                        HTTPStatus.OK,
                        {
                            "report": entry,
                            "reports": bridge.report_manager.list_reports(),
                        },
                    )
                    return
                if parsed.path == "/api/settings":
                    body = self._read_json_body()
                    self._send_json(HTTPStatus.OK, bridge.apply_settings(body))
                    return
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return
            except Exception as exc:
                logger.exception("API POST failed for %s", parsed.path)
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})
                return
            self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown endpoint: {parsed.path}"})

    return ThreadingHTTPServer((host, port), Handler)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run local BatterySense AI API bridge")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default localhost only)")
    parser.add_argument("--port", type=int, default=8765, help="Bind port (default 8765)")
    parser.add_argument("--config", type=Path, help="TOML settings file")
    parser.add_argument("--db", type=Path, help="Override local SQLite database path")
    parser.add_argument("--models-dir", type=Path, help="Override local model artifact directory")
    parser.add_argument("--static-dir", type=Path, help="Optional built React frontend/dist directory")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = Settings.load(args.config)
    db_path = args.db.expanduser() if args.db else settings.database_path
    models_dir = args.models_dir.expanduser() if args.models_dir else default_model_dir()
    static_dir = args.static_dir.expanduser() if args.static_dir else None
    bridge = BatterySenseBridge(settings=settings, database_path=db_path, model_dir=models_dir)
    server = create_server(bridge, host=args.host, port=args.port, static_dir=static_dir)
    logger.info("BatterySense AI local API running at http://%s:%d", args.host, args.port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        logger.info("Stopping local API server")
    finally:
        bridge.close()
        server.server_close()


if __name__ == "__main__":
    main()
