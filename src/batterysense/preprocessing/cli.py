"""Run the reusable local preprocessing and feature pipeline from a terminal."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from batterysense.config import Settings, user_data_dir
from batterysense.preprocessing.pipeline import load_and_process, write_phase2_exports


def main() -> None:
    parser = argparse.ArgumentParser(description="Audit and preprocess local BatterySense telemetry")
    parser.add_argument("--db", type=Path, help="Override local SQLite database path")
    parser.add_argument("--output", type=Path, help="Output directory for local processed CSV and JSON files")
    parser.add_argument("--config", type=Path, help="TOML settings file")
    parser.add_argument("--endpoint-percent", type=float, help="Target discharge endpoint SOC %% (0 to 50)")
    args = parser.parse_args()

    settings = Settings.load(args.config)
    database = args.db.expanduser() if args.db else settings.database_path
    if database is None:
        parser.error("No SQLite database path is configured")
    output = args.output.expanduser() if args.output else user_data_dir() / "processed"
    endpoint = args.endpoint_percent if args.endpoint_percent is not None else settings.discharge_endpoint_percent

    result = load_and_process(
        database,
        endpoint_percent=endpoint,
        min_partial_soc_drop_percent=settings.min_partial_soc_drop_percent,
    )
    paths = write_phase2_exports(result, output)
    print("Processed artifacts saved locally:")
    for name, path in paths.items():
        print(f"  {name}: {path}")
    print("Quality summary:")
    print(json.dumps({
        "source_row_counts": result.quality["source_row_counts"],
        "cleaned_row_counts": {
            key: value for key, value in result.quality.items() if key.endswith("_row_counts_cleaned")
        },
        "matched_battery_system_rows": result.quality["matched_battery_system_rows"],
        "runtime_labels_ready": result.quality["runtime_labels_ready"],
        "historical_degradation_ready": result.quality["historical_degradation_ready"],
        "quality_flags": result.quality["quality_flags"],
    }, indent=2, default=lambda value: value.item() if hasattr(value, "item") else str(value)))


if __name__ == "__main__":
    main()
