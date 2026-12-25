"""SQLite repository for local, timestamped monitoring history."""

from __future__ import annotations

import sqlite3
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from batterysense.models import MonitorSnapshot, utc_now_iso


_SCHEMA = """
CREATE TABLE IF NOT EXISTS device_info (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    manufacturer TEXT,
    model TEXT,
    os_version TEXT,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS battery_readings (
    id INTEGER PRIMARY KEY,
    sample_id TEXT,
    recorded_at TEXT NOT NULL,
    percent REAL,
    plugged INTEGER,
    seconds_left INTEGER,
    design_capacity_mwh INTEGER,
    full_charge_capacity_mwh INTEGER,
    health_percent REAL,
    cycle_count INTEGER,
    rate_mw INTEGER,
    voltage_mv INTEGER
);
CREATE TABLE IF NOT EXISTS system_readings (
    id INTEGER PRIMARY KEY,
    sample_id TEXT,
    recorded_at TEXT NOT NULL,
    static_recorded_at TEXT,
    cpu_percent REAL,
    memory_percent REAL,
    memory_used_bytes INTEGER,
    memory_total_bytes INTEGER,
    gpu_percent REAL,
    gpu_source TEXT,
    thermal_zone_celsius REAL,
    screen_brightness_percent INTEGER,
    power_mode TEXT,
    uptime_seconds INTEGER,
    manufacturer TEXT,
    model TEXT,
    os_version TEXT
);
CREATE TABLE IF NOT EXISTS application_usage (
    id INTEGER PRIMARY KEY,
    sample_id TEXT,
    recorded_at TEXT NOT NULL,
    pid INTEGER NOT NULL,
    process_created_at TEXT,
    name TEXT,
    cpu_percent REAL,
    memory_percent REAL,
    memory_rss_bytes INTEGER,
    has_visible_window INTEGER
);
CREATE TABLE IF NOT EXISTS startup_applications (
    id INTEGER PRIMARY KEY,
    seen_at TEXT NOT NULL,
    name TEXT NOT NULL,
    command TEXT,
    source TEXT NOT NULL,
    enabled INTEGER
);
CREATE INDEX IF NOT EXISTS idx_battery_recorded_at ON battery_readings(recorded_at);
CREATE INDEX IF NOT EXISTS idx_system_recorded_at ON system_readings(recorded_at);
CREATE INDEX IF NOT EXISTS idx_application_recorded_at ON application_usage(recorded_at);
CREATE INDEX IF NOT EXISTS idx_application_pid_time ON application_usage(pid, recorded_at);
CREATE INDEX IF NOT EXISTS idx_startup_seen_at ON startup_applications(seen_at);
"""


class SQLiteRepository:
    """Use a short-lived SQLite connection for each operation for thread safety."""

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path).expanduser()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=10.0)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 10000")
        return connection

    @contextmanager
    def _session(self) -> Generator[sqlite3.Connection, None, None]:
        connection = self._connect()
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def initialize(self) -> None:
        with self._session() as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.executescript(_SCHEMA)
            self._migrate_schema(connection)
            connection.execute("PRAGMA user_version = 4")

    @staticmethod
    def _migrate_schema(connection: sqlite3.Connection) -> None:
        additions = {
            "battery_readings": {"sample_id": "TEXT"},
            "system_readings": {
                "sample_id": "TEXT",
                "static_recorded_at": "TEXT",
                "gpu_source": "TEXT",
            },
            "application_usage": {"sample_id": "TEXT", "process_created_at": "TEXT"},
        }
        for table, columns in additions.items():
            present = {
                row[1]
                for row in connection.execute(f"PRAGMA table_info({table})").fetchall()
            }
            for name, sql_type in columns.items():
                if name not in present:
                    connection.execute(f"ALTER TABLE {table} ADD COLUMN {name} {sql_type}")
        connection.execute("CREATE INDEX IF NOT EXISTS idx_battery_sample_id ON battery_readings(sample_id)")
        connection.execute("CREATE INDEX IF NOT EXISTS idx_system_sample_id ON system_readings(sample_id)")
        connection.execute("CREATE INDEX IF NOT EXISTS idx_application_sample_id ON application_usage(sample_id)")

    def record_snapshot(self, snapshot: MonitorSnapshot) -> None:
        """Persist one coherent sample and optional static inventory atomically."""
        battery = asdict(snapshot.battery)
        system = asdict(snapshot.system)
        processes = [asdict(item) for item in snapshot.processes]
        with self._session() as connection:
            if snapshot.device is not None:
                connection.execute(
                    """INSERT INTO device_info(id, manufacturer, model, os_version, updated_at)
                       VALUES(1, ?, ?, ?, ?)
                       ON CONFLICT(id) DO UPDATE SET manufacturer=excluded.manufacturer,
                         model=excluded.model, os_version=excluded.os_version, updated_at=excluded.updated_at""",
                    (
                        snapshot.device.manufacturer,
                        snapshot.device.model,
                        snapshot.device.os_version,
                        utc_now_iso(),
                    ),
                )
            connection.execute(
                """INSERT INTO battery_readings(
                    sample_id, recorded_at, percent, plugged, seconds_left, design_capacity_mwh,
                    full_charge_capacity_mwh, health_percent, cycle_count, rate_mw, voltage_mv
                ) VALUES(:sample_id, :recorded_at, :percent, :plugged, :seconds_left, :design_capacity_mwh,
                    :full_charge_capacity_mwh, :health_percent, :cycle_count, :rate_mw, :voltage_mv)""",
                {**battery, "sample_id": snapshot.sample_id, "plugged": _to_db_bool(battery["plugged"])},
            )
            connection.execute(
                """INSERT INTO system_readings(
                    sample_id, recorded_at, static_recorded_at, cpu_percent, memory_percent,
                    memory_used_bytes, memory_total_bytes, gpu_percent, gpu_source,
                    thermal_zone_celsius, screen_brightness_percent, power_mode,
                    uptime_seconds, manufacturer, model, os_version
                ) VALUES(:sample_id, :recorded_at, :static_recorded_at, :cpu_percent,
                    :memory_percent, :memory_used_bytes, :memory_total_bytes,
                    :gpu_percent, :gpu_source, :thermal_zone_celsius,
                    :screen_brightness_percent, :power_mode, :uptime_seconds,
                    :manufacturer, :model, :os_version)""",
                {**system, "sample_id": snapshot.sample_id},
            )
            if processes:
                connection.executemany(
                    """INSERT INTO application_usage(
                        sample_id, recorded_at, pid, process_created_at, name, cpu_percent, memory_percent,
                        memory_rss_bytes, has_visible_window
                    ) VALUES(:sample_id, :recorded_at, :pid, :process_created_at, :name, :cpu_percent, :memory_percent,
                        :memory_rss_bytes, :has_visible_window)""",
                    [
                        {
                            **item,
                            "sample_id": snapshot.sample_id,
                            "has_visible_window": _to_db_bool(item["has_visible_window"]),
                        }
                        for item in processes
                    ],
                )
            if snapshot.startup_apps is not None and snapshot.startup_apps_updated:
                seen_at = utc_now_iso()
                connection.executemany(
                    """INSERT INTO startup_applications(seen_at, name, command, source, enabled)
                       VALUES(?, ?, ?, ?, ?)""",
                    [
                        (seen_at, app.name, app.command, app.source, _to_db_bool(app.enabled))
                        for app in snapshot.startup_apps
                    ],
                )

    def prune_before(self, cutoff: datetime) -> dict[str, int]:
        """Delete historical records older than a UTC cutoff; return deleted row counts."""
        if cutoff.tzinfo is None:
            cutoff = cutoff.replace(tzinfo=timezone.utc)
        cutoff_text = cutoff.astimezone(timezone.utc).isoformat(timespec="seconds")
        deleted: dict[str, int] = {}
        with self._session() as connection:
            for table, timestamp_column in (
                ("battery_readings", "recorded_at"),
                ("system_readings", "recorded_at"),
                ("application_usage", "recorded_at"),
                ("startup_applications", "seen_at"),
            ):
                cursor = connection.execute(
                    f"DELETE FROM {table} WHERE {timestamp_column} < ?", (cutoff_text,)
                )
                deleted[table] = cursor.rowcount
        return deleted

    def fetch_latest(self, table: str) -> dict[str, Any] | None:
        """Return the most recent row for a known history table."""
        allowed = {"battery_readings", "system_readings", "application_usage", "startup_applications"}
        if table not in allowed:
            raise ValueError(f"Unsupported history table: {table}")
        time_column = "seen_at" if table == "startup_applications" else "recorded_at"
        with self._session() as connection:
            row = connection.execute(
                f"SELECT * FROM {table} ORDER BY {time_column} DESC, id DESC LIMIT 1"
            ).fetchone()
            return dict(row) if row is not None else None

    def fetch_startup_applications(self) -> list[dict[str, Any]]:
        with self._session() as connection:
            rows = connection.execute(
                "SELECT * FROM startup_applications ORDER BY seen_at DESC, name COLLATE NOCASE"
            ).fetchall()
            return [dict(row) for row in rows]

    def count_rows(self, table: str) -> int:
        allowed = {
            "device_info",
            "battery_readings",
            "system_readings",
            "application_usage",
            "startup_applications",
        }
        if table not in allowed:
            raise ValueError(f"Unsupported table: {table}")
        with self._session() as connection:
            return int(connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])


def _to_db_bool(value: bool | None) -> int | None:
    return None if value is None else int(value)
