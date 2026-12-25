"""Terminal entry points for Phase 3 ML training/evaluation and one-click live analysis."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from batterysense.collectors.facade import TelemetryCollector
from batterysense.config import Settings
from batterysense.ml.schemas import default_model_dir
from batterysense.ml.service import BatterySenseMLService
from batterysense.preprocessing.pipeline import load_and_process


def train_main() -> None:
    """Train and evaluate eligible Phase 3 models from the local SQLite database."""
    parser = argparse.ArgumentParser(description="Train and evaluate BatterySense Phase 3 ML models locally")
    parser.add_argument("--db", type=Path, help="Override local SQLite database path")
    parser.add_argument("--models-dir", type=Path, help="Override local model artifact output directory")
    parser.add_argument("--config", type=Path, help="TOML settings file")
    parser.add_argument("--endpoint-percent", type=float, help="Target discharge endpoint SOC %% (0 to 50)")
    args = parser.parse_args()

    settings = Settings.load(args.config)
    database = args.db.expanduser() if args.db else settings.database_path
    if database is None:
        parser.error("No SQLite database path is configured")
    models_dir = args.models_dir.expanduser() if args.models_dir else default_model_dir()
    endpoint = args.endpoint_percent if args.endpoint_percent is not None else settings.discharge_endpoint_percent

    service = BatterySenseMLService(model_dir=models_dir)
    report = service.train_from_database(
        database,
        endpoint_percent=endpoint,
        min_partial_soc_drop_percent=settings.min_partial_soc_drop_percent,
    )
    print("BatterySense AI — Phase 3 Training & Evaluation Summary")
    print("=" * 68)
    print(f"Database: {database}")
    print(f"Model directory: {models_dir}")
    print(f"Discharge endpoint: <= {endpoint:g}% SOC")
    print(
        f"Runtime prediction status: {report['runtime_prediction']['status']} "
        f"(target_type: {report['runtime_prediction'].get('target_type')})"
    )
    print(f"  Reason: {report['runtime_prediction'].get('reason')}")
    if report["runtime_prediction"].get("selected_model"):
        print(f"  Selected model: {report['runtime_prediction']['selected_model']}")
    print(f"Battery health status: {report['battery_health_and_degradation']['current_health']['status']}")
    print(f"Degradation forecast status: {report['battery_health_and_degradation']['degradation_forecast']['status']}")
    print(f"  Reason: {report['battery_health_and_degradation']['degradation_forecast'].get('reason')}")
    print(f"Abnormal drain status: {report['abnormal_drain_detection']['status']}")
    print(f"  Reason: {report['abnormal_drain_detection'].get('reason', 'trained')}")
    if report.get("report_path"):
        print(f"Evaluation report saved: {report['report_path']}")


def analyze_main() -> None:
    """Perform a one-click read-only live battery analysis on the current laptop."""
    parser = argparse.ArgumentParser(description="Run one-click BatterySense ML analysis on live telemetry")
    parser.add_argument("--db", type=Path, help="Optional local SQLite database path for historical context")
    parser.add_argument("--models-dir", type=Path, help="Override local model artifact directory")
    parser.add_argument("--config", type=Path, help="TOML settings file")
    parser.add_argument("--json", action="store_true", help="Output structured JSON (React-ready payload)")
    parser.add_argument("--endpoint-percent", type=float, help="Target discharge endpoint SOC %% (0 to 50)")
    parser.add_argument("--no-auto-retrain", action="store_true", help="Disable automatic model retraining")
    args = parser.parse_args()

    settings = Settings.load(args.config)
    database = args.db.expanduser() if args.db else settings.database_path
    models_dir = args.models_dir.expanduser() if args.models_dir else default_model_dir()
    endpoint = args.endpoint_percent if args.endpoint_percent is not None else settings.discharge_endpoint_percent

    collector = TelemetryCollector(static_refresh_seconds=settings.static_refresh_seconds)
    snapshot = collector.collect()

    history = None
    if database is not None and database.exists():
        try:
            history = load_and_process(
                database,
                endpoint_percent=endpoint,
                min_partial_soc_drop_percent=settings.min_partial_soc_drop_percent,
            )
        except Exception:
            history = None

    service = BatterySenseMLService(model_dir=models_dir)
    analysis = service.analyze_snapshot(
        snapshot,
        history=history,
        endpoint_percent=endpoint,
        auto_retrain=settings.auto_retrain and not args.no_auto_retrain,
        min_new_rows_for_retrain=settings.min_new_rows_for_retrain,
    )

    if args.json:
        print(json.dumps(analysis, indent=2))
        return

    _print_analysis(analysis)


def _print_analysis(analysis: dict) -> None:
    snap = analysis["snapshot_summary"]
    runtime = analysis["runtime_prediction"]
    health = analysis["battery_health"]["current_health"]
    forecast = analysis["battery_health"]["degradation_forecast"]
    anomaly = analysis["drain_anomaly"]
    apps = analysis["application_analysis"]
    startups = analysis["startup_analysis"]
    explain = analysis["explanations"]

    def show(val: object | None, suffix: str = "") -> str:
        return "Unavailable" if val is None else f"{val}{suffix}"

    print("\n" + "=" * 72)
    print(f"BatterySense AI — Live Analysis  |  UTC {analysis['metadata']['recorded_at']}")
    print("=" * 72)
    print(
        f"Battery: {show(snap['battery_percent'], '%')}  |  Plugged in: {show(snap['plugged'])}  |  "
        f"CPU: {show(snap['cpu_percent'], '%')}  |  RAM: {show(snap['memory_percent'], '%')}"
    )
    print(
        f"Power mode: {show(snap['power_mode'])}  |  "
        f"Brightness: {show(snap['screen_brightness_percent'], '%')}  |  "
        f"Thermal zone: {show(snap['thermal_zone_celsius'], ' °C')}"
    )

    print("\n[1] Runtime Prediction")
    print(
        f"  Status: {runtime['status']}  |  Source: {runtime['source']}  |  "
        f"Origin: {runtime.get('prediction_origin')}  |  "
        f"Endpoint: <= {runtime.get('endpoint_percent', 5.0):g}%  |  "
        f"Confidence: {runtime['confidence']}  |  Estimate: {show(runtime['formatted'])}"
    )
    print(f"  Note: {runtime['reason']}")
    retrain = analysis["metadata"].get("auto_retrain", {})
    if retrain.get("retrained"):
        print(f"  Auto-retrain: updated personalized models ({retrain.get('reason')})")

    print("\n[2] Battery Health & Degradation")
    print(
        f"  Current Health: {show(health['health_percent'], '%')} ({health['source']}, "
        f"condition: {health['condition']})  |  "
        f"Capacity: {show(health['full_charge_capacity_mwh'], ' mWh')} / "
        f"{show(health['design_capacity_mwh'], ' mWh')}  |  Cycles: {show(health['cycle_count'])}"
    )
    print(f"  Degradation Forecast: {forecast['status']} ({forecast['source']})")
    if forecast.get("reason"):
        print(f"  Note: {forecast['reason']}")

    print("\n[3] Abnormal Drain Detection")
    print(
        f"  Status: {anomaly['status']}  |  Anomaly: {show(anomaly['is_anomaly'])}  |  "
        f"Severity: {anomaly['severity']}"
    )
    print(f"  Note: {anomaly['reason']}")

    print("\n[4] Top Application Activity (NOT direct power measurements)")
    for app in apps.get("top_applications", [])[:5]:
        bg = "background" if app["is_background"] is True else "foreground" if app["is_background"] is False else "unknown"
        print(
            f"  {app['name'][:28]:<28} CPU {show(app['cpu_percent_sum'], '%'):>7}  "
            f"RAM {show(app['memory_percent_sum'], '%'):>7}  "
            f"Score {app['activity_score']:>6.2f}  [{bg}, {app['impact_level']}]"
        )
    print(
        f"  Startup entries (read-only): {startups['total_entries']} total "
        f"({startups['enabled_count']} enabled, {startups['disabled_count']} disabled, "
        f"{startups['unknown_status_count']} unknown)"
    )

    print("\n[5] Explainable AI")
    print(f"  Status: {explain['status']}  |  Method: {explain['method']}")
    if explain.get("reason"):
        print(f"  Note: {explain['reason']}")
    print("\nRead-only local analysis complete. No processes modified or data uploaded.")


if __name__ == "__main__":
    analyze_main()
