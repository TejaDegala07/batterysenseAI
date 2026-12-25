"""Terminal demonstration for Phase 1 real-time monitoring."""

from __future__ import annotations

import argparse
import logging
import time
from dataclasses import replace
from pathlib import Path

from batterysense.collectors.facade import TelemetryCollector
from batterysense.config import Settings, user_data_dir
from batterysense.database.repository import SQLiteRepository
from batterysense.logging_config import configure_logging
from batterysense.models import MonitorSnapshot
from batterysense.monitoring.service import MonitoringService


def _availability(snapshot: MonitorSnapshot) -> list[tuple[str, object | None]]:
    battery, system = snapshot.battery, snapshot.system
    return [
        ("Battery percentage", battery.percent),
        ("Charging/AC state", battery.plugged),
        ("Design capacity", battery.design_capacity_mwh),
        ("Full-charge capacity", battery.full_charge_capacity_mwh),
        ("Battery health estimate", battery.health_percent),
        ("Charging cycle count", battery.cycle_count),
        ("Charge/discharge rate", battery.rate_mw),
        ("CPU usage", system.cpu_percent),
        ("RAM usage", system.memory_percent),
        ("GPU usage", system.gpu_percent),
        ("Thermal-zone temperature", system.thermal_zone_celsius),
        ("Screen brightness", system.screen_brightness_percent),
        ("Active power scheme", system.power_mode),
        ("Device manufacturer/model", system.model or system.manufacturer),
        ("Startup inventory", snapshot.startup_apps),
    ]


def _print_snapshot(snapshot: MonitorSnapshot) -> None:
    battery, system = snapshot.battery, snapshot.system
    def show(value: object | None, suffix: str = "") -> str:
        return "Unavailable" if value is None else f"{value}{suffix}"

    print("\n" + "=" * 72)
    print(f"BatterySense AI  |  UTC {battery.recorded_at}")
    print(
        f"Battery {show(battery.percent, '%')}  |  Plugged in {show(battery.plugged)}  |  "
        f"OS runtime estimate {show(battery.seconds_left, ' s')}"
    )
    print(
        f"Health {show(battery.health_percent, '%')}  |  Design/full capacity "
        f"{show(battery.design_capacity_mwh, ' mWh')} / {show(battery.full_charge_capacity_mwh, ' mWh')}  |  "
        f"Cycles {show(battery.cycle_count)}  |  Rate {show(battery.rate_mw, ' mW')}"
    )
    print(
        f"CPU {show(system.cpu_percent, '%')}  |  RAM {show(system.memory_percent, '%')}  |  "
        f"Thermal zone {show(system.thermal_zone_celsius, ' °C')}  |  "
        f"Brightness {show(system.screen_brightness_percent, '%')}  |  "
        f"Power mode {show(system.power_mode)}"
    )
    print(
        f"Device {show(system.manufacturer)} {show(system.model)}  |  "
        f"OS {show(system.os_version)}  |  Uptime {show(system.uptime_seconds, ' s')}  |  "
        f"Processes {len(snapshot.processes)}"
    )
    available = [label for label, value in _availability(snapshot) if value is not None]
    unavailable = [label for label, value in _availability(snapshot) if value is None]
    print("Available: " + (", ".join(available) or "none reported"))
    print("Unavailable: " + (", ".join(unavailable) or "none"))
    top = sorted(
        snapshot.processes,
        key=lambda item: (item.memory_rss_bytes or 0),
        reverse=True,
    )[:5]
    if top:
        print("Largest process memory users (activity metrics only, not power):")
        for process in top:
            name = process.name or "<unknown>"
            cpu = "n/a" if process.cpu_percent is None else f"{process.cpu_percent:.1f}%"
            memory = "n/a" if process.memory_percent is None else f"{process.memory_percent:.2f}%"
            window = (
                "yes" if process.has_visible_window is True
                else "no" if process.has_visible_window is False
                else "unknown"
            )
            print(
                f"  PID {process.pid:>6}  {name[:32]:<32} CPU {cpu:>6}  "
                f"RAM {memory:>7}  visible-window {window}"
            )
    if snapshot.startup_apps:
        print("Startup entries (read-only; status is unknown when Windows does not expose it):")
        for app in snapshot.startup_apps[:10]:
            enabled = "enabled" if app.enabled is True else "disabled" if app.enabled is False else "unknown"
            print(f"  {app.name[:40]:<40} {enabled:<8} [{app.source}]")
    print("Monitoring is read-only. Press Ctrl+C to stop.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Collect local BatterySense telemetry")
    parser.add_argument("--config", type=Path, help="TOML settings file")
    parser.add_argument("--db", type=Path, help="Override the local SQLite database path")
    parser.add_argument("--interval", type=int, help="Override the sampling interval in seconds")
    args = parser.parse_args()

    settings = Settings.load(args.config)
    if args.interval is not None:
        if args.interval < 5:
            parser.error("--interval must be at least 5 seconds")
        settings = replace(settings, interval_seconds=args.interval)
    if args.db is not None:
        settings = replace(settings, database_path=args.db.expanduser())
    configure_logging(settings.log_level, user_data_dir() / "logs")
    database_path = settings.database_path or user_data_dir() / "batterysense.sqlite3"
    repository = SQLiteRepository(database_path)

    logging.getLogger(__name__).info("Database: %s", database_path)
    logging.getLogger(__name__).info(
        "Sampling every %s seconds; static inventory refresh every %s seconds",
        settings.interval_seconds,
        settings.static_refresh_seconds,
    )
    collector = TelemetryCollector(settings.static_refresh_seconds)
    service = MonitoringService(
        collector=collector,
        repository=repository,
        interval_seconds=settings.interval_seconds,
        retention_days=settings.retention_days,
        on_snapshot=_print_snapshot,
    )
    service.start()
    try:
        while service.state.value != "stopped":
            time.sleep(0.5)
    except KeyboardInterrupt:
        logging.getLogger(__name__).info("Shutdown requested")
    finally:
        if not service.stop(timeout=15.0):
            logging.getLogger(__name__).warning("Monitor has not stopped yet; worker is daemonized")


if __name__ == "__main__":
    main()
