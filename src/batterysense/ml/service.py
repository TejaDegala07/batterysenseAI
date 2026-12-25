"""Unified local ML service for training, automatic retraining, and one-click analysis."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd

from batterysense.ml.anomaly import ANOMALY_ARTIFACT_NAME, detect_drain_anomaly, train_anomaly_detector
from batterysense.ml.applications import analyze_applications, analyze_startup_applications
from batterysense.ml.artifacts import load_artifact
from batterysense.ml.explainability import explain_runtime_prediction
from batterysense.ml.health import analyze_battery_health
from batterysense.ml.runtime import RUNTIME_ARTIFACT_NAME, predict_runtime, train_runtime_models
from batterysense.ml.schemas import (
    DEFAULT_ENDPOINT_PERCENT,
    MODEL_SCHEMA_VERSION,
    RUNTIME_PARTIAL_TARGET_COLUMN,
    RUNTIME_TARGET_COLUMN,
    default_model_dir,
    json_safe,
)
from batterysense.models import MonitorSnapshot, utc_now_iso
from batterysense.preprocessing.pipeline import PipelineResult, load_and_process

TRAINING_STATE_FILE = "training_state.json"


def snapshot_to_features(
    snapshot: MonitorSnapshot,
    history: PipelineResult | None = None,
) -> dict[str, Any]:
    """Convert one live MonitorSnapshot into the feature dictionary expected by Phase 3 models."""
    battery = snapshot.battery
    system = snapshot.system
    processes = snapshot.processes

    cpu_vals = [p.cpu_percent for p in processes if p.cpu_percent is not None]
    mem_vals = [p.memory_percent for p in processes if p.memory_percent is not None]
    bg_count = (
        sum(1 for p in processes if p.has_visible_window is False)
        if any(p.has_visible_window is not None for p in processes)
        else None
    )

    cpu_rolling = system.cpu_percent
    mem_rolling = system.memory_percent
    discharge_rate = None
    if history is not None and not history.merged.empty:
        latest = history.merged.iloc[-1]
        if "cpu_percent_rolling_mean" in history.merged.columns and pd.notna(latest.get("cpu_percent_rolling_mean")):
            cpu_rolling = float(latest["cpu_percent_rolling_mean"])
        if "memory_percent_rolling_mean" in history.merged.columns and pd.notna(latest.get("memory_percent_rolling_mean")):
            mem_rolling = float(latest["memory_percent_rolling_mean"])
        if (
            battery.plugged is False
            and "discharge_rate_percent_per_hour" in history.merged.columns
            and pd.notna(latest.get("discharge_rate_percent_per_hour"))
        ):
            discharge_rate = float(latest["discharge_rate_percent_per_hour"])

    # Only use GPU value if collector recorded explicit provider provenance.
    verified_gpu = system.gpu_percent if system.gpu_source else None

    return {
        "percent": battery.percent,
        "plugged": battery.plugged,
        "rate_mw": battery.rate_mw,
        "cpu_percent": system.cpu_percent,
        "memory_percent": system.memory_percent,
        "gpu_percent": verified_gpu,
        "thermal_zone_celsius": system.thermal_zone_celsius,
        "screen_brightness_percent": system.screen_brightness_percent,
        "power_mode": system.power_mode,
        "uptime_seconds": system.uptime_seconds,
        "cpu_percent_rolling_mean": cpu_rolling,
        "memory_percent_rolling_mean": mem_rolling,
        "process_cpu_percent_sum": round(sum(cpu_vals), 2) if cpu_vals else None,
        "process_memory_percent_mean": round(sum(mem_vals) / len(mem_vals), 4) if mem_vals else None,
        "process_count": len(processes) if processes else None,
        "background_process_count": bg_count,
        "discharge_rate_percent_per_hour": discharge_rate,
    }


def _count_training_signals(result: PipelineResult) -> dict[str, int]:
    merged = result.merged
    observed_rows = 0
    partial_rows = 0
    discharging_rows = 0
    if not merged.empty:
        if RUNTIME_TARGET_COLUMN in merged.columns:
            observed_rows = int(pd.to_numeric(merged[RUNTIME_TARGET_COLUMN], errors="coerce").notna().sum())
        if RUNTIME_PARTIAL_TARGET_COLUMN in merged.columns:
            partial_rows = int(pd.to_numeric(merged[RUNTIME_PARTIAL_TARGET_COLUMN], errors="coerce").notna().sum())
        if "plugged" in merged.columns:
            discharging_rows = int(merged["plugged"].eq(False).sum())
    health_obs = 0
    if not result.batteries.empty and "health_percent_calculated" in result.batteries.columns:
        health_obs = int(pd.to_numeric(result.batteries["health_percent_calculated"], errors="coerce").notna().sum())
    return {
        "observed_runtime_rows": observed_rows,
        "partial_runtime_rows": partial_rows,
        "discharging_rows": discharging_rows,
        "health_observations": health_obs,
    }


class BatterySenseMLService:
    """Coordinate Phase 3 ML training, automatic retraining, and React-ready local inference."""

    def __init__(self, model_dir: Path | str | None = None) -> None:
        self.model_dir = Path(model_dir) if model_dir is not None else default_model_dir()
        self._runtime_bundle: dict[str, Any] | None = None
        self._anomaly_bundle: dict[str, Any] | None = None
        self.reload_models()

    def reload_models(self) -> None:
        self._runtime_bundle, _ = load_artifact(self.model_dir, RUNTIME_ARTIFACT_NAME)
        self._anomaly_bundle, _ = load_artifact(self.model_dir, ANOMALY_ARTIFACT_NAME)

    def _state_path(self) -> Path:
        return self.model_dir / TRAINING_STATE_FILE

    def load_training_state(self) -> dict[str, Any]:
        path = self._state_path()
        if not path.exists():
            return {}
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _save_training_state(self, signals: dict[str, int], report: dict[str, Any]) -> None:
        self.model_dir.mkdir(parents=True, exist_ok=True)
        runtime_info = report.get("runtime_prediction", {})
        anomaly_info = report.get("abnormal_drain_detection", {})
        degrad_info = report.get("battery_health_and_degradation", {}).get("degradation_forecast", {})
        state = {
            "updated_at": utc_now_iso(),
            "signals": signals,
            "runtime_status": runtime_info.get("status"),
            "runtime_target_type": runtime_info.get("target_type"),
            "runtime_selected_model": runtime_info.get("selected_model"),
            "anomaly_status": anomaly_info.get("status"),
            "degradation_status": degrad_info.get("status"),
        }
        self._state_path().write_text(json.dumps(json_safe(state), indent=2), encoding="utf-8")

    def should_retrain(
        self,
        result: PipelineResult,
        *,
        runtime_min_rows: int = 20,
        anomaly_min_rows: int = 20,
        min_new_rows: int = 10,
    ) -> tuple[bool, str]:
        """Decide whether enough new genuine telemetry arrived to justify retraining."""
        signals = _count_training_signals(result)
        state = self.load_training_state()
        prev = state.get("signals", {})

        # First-time eligibility checks.
        if self._runtime_bundle is None and (
            signals["observed_runtime_rows"] >= runtime_min_rows
            or signals["partial_runtime_rows"] >= runtime_min_rows
        ):
            return True, "Sufficient genuine runtime data is now available for initial model training."
        if self._anomaly_bundle is None and signals["discharging_rows"] >= anomaly_min_rows:
            return True, "Sufficient discharging telemetry is now available for initial anomaly baseline training."

        # Upgrade from provisional partial-session model to observed-session model.
        if (
            self._runtime_bundle is not None
            and self._runtime_bundle.get("is_provisional", False)
            and signals["observed_runtime_rows"] >= runtime_min_rows
        ):
            return True, "Complete observed discharge sessions are now available to upgrade provisional runtime model."

        # Incremental improvement when enough new rows arrive.
        if signals["observed_runtime_rows"] - prev.get("observed_runtime_rows", 0) >= min_new_rows:
            return True, f"Collected at least {min_new_rows} new observed runtime rows since last training."
        if (
            self._runtime_bundle is not None
            and self._runtime_bundle.get("is_provisional", False)
            and signals["partial_runtime_rows"] - prev.get("partial_runtime_rows", 0) >= min_new_rows
        ):
            return True, f"Collected at least {min_new_rows} new partial-session rows since last training."
        if signals["discharging_rows"] - prev.get("discharging_rows", 0) >= min_new_rows:
            return True, f"Collected at least {min_new_rows} new discharging rows for anomaly detection."
        if (
            state.get("degradation_status") != "ready"
            and signals["health_observations"] >= 10
            and signals["health_observations"] > prev.get("health_observations", 0)
        ):
            return True, "New battery capacity observations are available to evaluate degradation forecasting."

        return False, "No sufficient new genuine telemetry since last check."

    def maybe_retrain(
        self,
        result: PipelineResult,
        *,
        endpoint_percent: float = DEFAULT_ENDPOINT_PERCENT,
        runtime_min_rows: int = 20,
        runtime_min_sessions: int = 2,
        health_min_observations: int = 10,
        health_min_span_days: float = 7.0,
        anomaly_min_rows: int = 20,
        min_new_rows: int = 10,
        allow_partial_targets: bool = True,
    ) -> dict[str, Any]:
        """Automatically retrain personalized models only when genuine new data warrants it."""
        needed, reason = self.should_retrain(
            result,
            runtime_min_rows=runtime_min_rows,
            anomaly_min_rows=anomaly_min_rows,
            min_new_rows=min_new_rows,
        )
        if not needed:
            return {"retrained": False, "reason": reason}
        report = self.train_from_pipeline_result(
            result,
            endpoint_percent=endpoint_percent,
            runtime_min_rows=runtime_min_rows,
            runtime_min_sessions=runtime_min_sessions,
            health_min_observations=health_min_observations,
            health_min_span_days=health_min_span_days,
            anomaly_min_rows=anomaly_min_rows,
            allow_partial_targets=allow_partial_targets,
        )
        return {
            "retrained": True,
            "reason": reason,
            "runtime_status": report["runtime_prediction"]["status"],
            "runtime_target_type": report["runtime_prediction"].get("target_type"),
            "anomaly_status": report["abnormal_drain_detection"]["status"],
            "degradation_status": report["battery_health_and_degradation"]["degradation_forecast"]["status"],
        }

    def train_from_database(
        self,
        database_path: Path | str,
        *,
        endpoint_percent: float = DEFAULT_ENDPOINT_PERCENT,
        min_partial_soc_drop_percent: float = 5.0,
        runtime_min_rows: int = 20,
        runtime_min_sessions: int = 2,
        health_min_observations: int = 10,
        health_min_span_days: float = 7.0,
        anomaly_min_rows: int = 20,
        allow_partial_targets: bool = True,
        write_report: bool = True,
    ) -> dict[str, Any]:
        """Run Phase 2 preprocessing read-only and train all eligible Phase 3 models."""
        result = load_and_process(
            database_path,
            endpoint_percent=endpoint_percent,
            min_partial_soc_drop_percent=min_partial_soc_drop_percent,
        )
        return self.train_from_pipeline_result(
            result,
            endpoint_percent=endpoint_percent,
            runtime_min_rows=runtime_min_rows,
            runtime_min_sessions=runtime_min_sessions,
            health_min_observations=health_min_observations,
            health_min_span_days=health_min_span_days,
            anomaly_min_rows=anomaly_min_rows,
            allow_partial_targets=allow_partial_targets,
            write_report=write_report,
        )

    def train_from_pipeline_result(
        self,
        result: PipelineResult,
        *,
        endpoint_percent: float = DEFAULT_ENDPOINT_PERCENT,
        runtime_min_rows: int = 20,
        runtime_min_sessions: int = 2,
        health_min_observations: int = 10,
        health_min_span_days: float = 7.0,
        anomaly_min_rows: int = 20,
        anomaly_label_column: str | None = None,
        allow_partial_targets: bool = True,
        write_report: bool = True,
    ) -> dict[str, Any]:
        """Train and evaluate all eligible ML modules from a preprocessed PipelineResult."""
        runtime_report = train_runtime_models(
            result.merged,
            model_dir=self.model_dir,
            min_rows=runtime_min_rows,
            min_sessions=runtime_min_sessions,
            endpoint_percent=endpoint_percent,
            allow_partial_targets=allow_partial_targets,
        )
        health_report = analyze_battery_health(
            result.batteries,
            model_dir=self.model_dir,
            min_observations=health_min_observations,
            min_span_days=health_min_span_days,
        )
        anomaly_report = train_anomaly_detector(
            result.merged,
            model_dir=self.model_dir,
            min_rows=anomaly_min_rows,
            label_column=anomaly_label_column,
        )
        self.reload_models()

        evaluation_report = json_safe(
            {
                "schema_version": MODEL_SCHEMA_VERSION,
                "generated_at": utc_now_iso(),
                "local_only": True,
                "model_dir": str(self.model_dir),
                "endpoint_percent": float(endpoint_percent),
                "data_summary": {
                    "source_row_counts": result.quality.get("source_row_counts", {}),
                    "matched_battery_system_rows": result.quality.get("matched_battery_system_rows", 0),
                    "runtime_labels_ready": result.quality.get("runtime_labels_ready", False),
                    "partial_runtime_estimates_ready": result.quality.get("partial_runtime_estimates_ready", False),
                    "historical_degradation_ready": result.quality.get("historical_degradation_ready", False),
                },
                "runtime_prediction": runtime_report,
                "battery_health_and_degradation": health_report,
                "abnormal_drain_detection": anomaly_report,
                "limitations": [
                    "No synthetic readings or fabricated metrics are used.",
                    "Partial-session runtime estimates are kept separate from observed discharge-endpoint labels.",
                    "Per-process CPU/RAM metrics are activity indicators, not measured electrical power.",
                    "Models remain in honest fallback/insufficient_data mode until enough genuine local history is collected.",
                ],
            }
        )

        self._save_training_state(_count_training_signals(result), evaluation_report)

        if write_report:
            self.model_dir.mkdir(parents=True, exist_ok=True)
            report_path = self.model_dir / "model_evaluation_report.json"
            report_path.write_text(json.dumps(evaluation_report, indent=2), encoding="utf-8")
            evaluation_report["report_path"] = str(report_path)

        return evaluation_report

    def analyze_snapshot(
        self,
        snapshot: MonitorSnapshot,
        *,
        history: PipelineResult | None = None,
        top_n_apps: int = 10,
        endpoint_percent: float = DEFAULT_ENDPOINT_PERCENT,
        auto_retrain: bool = True,
        min_new_rows_for_retrain: int = 10,
    ) -> dict[str, Any]:
        """Run one-click local analysis on a live MonitorSnapshot with optional auto-retraining."""
        retrain_info: dict[str, Any] = {"retrained": False, "reason": "Auto-retraining disabled or no history provided."}
        if auto_retrain and history is not None:
            retrain_info = self.maybe_retrain(
                history,
                endpoint_percent=endpoint_percent,
                min_new_rows=min_new_rows_for_retrain,
            )

        features = snapshot_to_features(snapshot, history=history)
        battery = snapshot.battery
        capacity_mwh = battery.full_charge_capacity_mwh or battery.design_capacity_mwh

        runtime_result = predict_runtime(
            features,
            plugged=battery.plugged,
            os_seconds_left=battery.seconds_left,
            bundle=self._runtime_bundle,
            endpoint_percent=endpoint_percent,
            capacity_mwh=capacity_mwh,
        )

        batteries_df = history.batteries if history is not None else pd.DataFrame()
        health_result = analyze_battery_health(
            batteries_df,
            current_design_capacity_mwh=battery.design_capacity_mwh,
            current_full_charge_capacity_mwh=battery.full_charge_capacity_mwh,
            current_cycle_count=battery.cycle_count,
        )

        anomaly_result = detect_drain_anomaly(
            features,
            plugged=battery.plugged,
            power_mode=snapshot.system.power_mode,
            bundle=self._anomaly_bundle,
        )

        app_result = analyze_applications(
            snapshot.processes,
            history_processes=history.processes if history is not None else None,
            merged_history=history.merged if history is not None else None,
            top_n=top_n_apps,
        )
        startup_result = analyze_startup_applications(snapshot.startup_apps)

        explanation_result = explain_runtime_prediction(features, self._runtime_bundle)

        return json_safe(
            {
                "metadata": {
                    "schema_version": MODEL_SCHEMA_VERSION,
                    "sample_id": snapshot.sample_id,
                    "recorded_at": battery.recorded_at,
                    "local_only": True,
                    "read_only": True,
                    "endpoint_percent": float(endpoint_percent),
                    "auto_retrain": retrain_info,
                    "data_notes": {
                        "runtime_source": runtime_result.get("source"),
                        "runtime_origin": runtime_result.get("prediction_origin"),
                        "health_source": health_result["current_health"].get("source"),
                        "degradation_source": health_result["degradation_forecast"].get("source"),
                        "anomaly_source": anomaly_result.get("source"),
                        "application_metrics": "activity_and_correlated_estimates_only",
                    },
                },
                "snapshot_summary": {
                    "battery_percent": battery.percent,
                    "plugged": battery.plugged,
                    "rate_mw": battery.rate_mw,
                    "voltage_mv": battery.voltage_mv,
                    "cpu_percent": snapshot.system.cpu_percent,
                    "memory_percent": snapshot.system.memory_percent,
                    "thermal_zone_celsius": snapshot.system.thermal_zone_celsius,
                    "screen_brightness_percent": snapshot.system.screen_brightness_percent,
                    "power_mode": snapshot.system.power_mode,
                },
                "runtime_prediction": runtime_result,
                "battery_health": health_result,
                "drain_anomaly": anomaly_result,
                "application_analysis": app_result,
                "startup_analysis": startup_result,
                "explanations": explanation_result,
            }
        )
