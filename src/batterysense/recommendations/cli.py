"""Terminal entry point for Phase 4 one-click recommendations, alerts, and what-if analysis."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from batterysense.collectors.facade import TelemetryCollector
from batterysense.config import Settings
from batterysense.ml.schemas import default_model_dir
from batterysense.preprocessing.pipeline import load_and_process
from batterysense.recommendations.service import BatterySenseAdvisorService


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run one-click BatterySense recommendations, smart alerts, and what-if analysis"
    )
    parser.add_argument("--db", type=Path, help="Optional local SQLite database path for historical context")
    parser.add_argument("--models-dir", type=Path, help="Override local model artifact directory")
    parser.add_argument("--config", type=Path, help="TOML settings file")
    parser.add_argument("--endpoint-percent", type=float, help="Target discharge endpoint SOC %% (0 to 50)")
    parser.add_argument("--no-auto-retrain", action="store_true", help="Disable automatic model retraining")
    parser.add_argument("--json", action="store_true", help="Output structured JSON (React-ready payload)")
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

    advisor = BatterySenseAdvisorService(model_dir=models_dir)
    result = advisor.advise_snapshot(
        snapshot,
        history=history,
        endpoint_percent=endpoint,
        auto_retrain=settings.auto_retrain and not args.no_auto_retrain,
        min_new_rows_for_retrain=settings.min_new_rows_for_retrain,
    )

    if args.json:
        print(json.dumps(result, indent=2))
        return

    _print_advisor_report(result)


def _print_advisor_report(result: dict) -> None:
    snap = result["snapshot_summary"]
    runtime = result["runtime_prediction"]
    recs = result["recommendations"]
    alerts = result["smart_alerts"]["alerts"]
    what_if = result["what_if_analysis"]

    def show(val: object | None, suffix: str = "") -> str:
        return "Unavailable" if val is None else f"{val}{suffix}"

    print("\n" + "=" * 74)
    print(f"BatterySense AI — Optimization & Smart Advisor  |  UTC {result['metadata']['recorded_at']}")
    print("=" * 74)
    print(
        f"Battery: {show(snap['battery_percent'], '%')}  |  Plugged in: {show(snap['plugged'])}  |  "
        f"Runtime: {show(runtime['formatted'])} ({runtime['source']})  |  "
        f"Power mode: {show(snap['power_mode'])}"
    )

    print(f"\n[1] Smart Alerts ({len(alerts)})")
    if not alerts:
        print("  No active alerts.")
    for alert in alerts:
        print(f"  [{alert['severity'].upper():<8}] {alert['title']}: {alert['message']}")

    print(f"\n[2] Personalized Recommendations ({recs['total_recommendations']})")
    if not recs["recommendations"]:
        print("  No optimization actions needed based on current available telemetry.")
    for rec in recs["recommendations"][:8]:
        print(
            f"  [{rec['priority'].upper():<6} | impact: {rec['estimated_battery_impact']:<8} | "
            f"conf: {rec['confidence']:<6}] {rec['title']}"
        )
        print(f"    Action: {rec['suggested_action']}")

    print(f"\n[3] What-If Analysis (mode: {what_if['mode']})")
    if not what_if["scenarios"]:
        print("  No applicable scenarios for current state.")
    for sc in what_if["scenarios"]:
        if sc["status"] == "ready":
            print(
                f"  - {sc['description']}: {sc['baseline_formatted']} → {sc['estimated_formatted']} "
                f"({sc['delta_minutes']:+.1f} min, {sc['source']})"
            )
        else:
            print(f"  - {sc['description']}: {sc['status']} ({sc.get('reason')})")

    print("\nRead-only advisory complete. No apps closed, startups disabled, or settings changed.")


if __name__ == "__main__":
    main()
