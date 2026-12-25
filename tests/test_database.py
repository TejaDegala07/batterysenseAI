from dataclasses import replace
from datetime import datetime, timezone

from batterysense.database.repository import SQLiteRepository
from batterysense.models import (
    BatteryReading,
    DeviceInfo,
    MonitorSnapshot,
    ProcessReading,
    StartupApplication,
    SystemReading,
)


def make_snapshot() -> MonitorSnapshot:
    return MonitorSnapshot(
        battery=BatteryReading(percent=61.0, plugged=False),
        system=SystemReading(
            recorded_at="2026-01-01T00:00:01+00:00",
            static_recorded_at="2026-01-01T00:00:00+00:00",
            cpu_percent=12.5,
            memory_percent=48.0,
            gpu_percent=12.5,
            gpu_source="test-provider",
        ),
        processes=[
            ProcessReading(
                recorded_at="2026-01-01T00:00:00+00:00",
                pid=123,
                name="example",
                cpu_percent=None,
                memory_percent=1.0,
                memory_rss_bytes=1024,
                has_visible_window=None,
                process_created_at="2025-12-31T23:59:00+00:00",
            )
        ],
        device=DeviceInfo("Maker", "Model", "Windows test"),
        startup_apps=[StartupApplication("Example", "example.exe", "HKCU Run", None)],
        startup_apps_updated=True,
    )


def test_snapshot_persists_and_can_be_retrieved(tmp_path):
    repository = SQLiteRepository(tmp_path / "history.sqlite3")
    repository.record_snapshot(make_snapshot())

    battery = repository.fetch_latest("battery_readings")
    system = repository.fetch_latest("system_readings")
    app = repository.fetch_latest("application_usage")
    startup = repository.fetch_latest("startup_applications")

    assert battery["percent"] == 61.0
    assert battery["plugged"] == 0
    assert system["cpu_percent"] == 12.5
    assert system["static_recorded_at"] == "2026-01-01T00:00:00+00:00"
    assert system["gpu_source"] == "test-provider"
    assert app["pid"] == 123
    assert app["process_created_at"] == "2025-12-31T23:59:00+00:00"
    assert battery["sample_id"] == system["sample_id"] == app["sample_id"]
    assert startup["enabled"] is None
    assert repository.count_rows("device_info") == 1
    assert repository.count_rows("application_usage") == 1


def test_retention_prunes_all_time_series_tables(tmp_path):
    repository = SQLiteRepository(tmp_path / "history.sqlite3")
    repository.record_snapshot(make_snapshot())

    deleted = repository.prune_before(datetime(2035, 1, 1, tzinfo=timezone.utc))

    assert deleted["battery_readings"] == 1
    assert deleted["system_readings"] == 1
    assert deleted["application_usage"] == 1
    assert deleted["startup_applications"] == 1
    assert repository.count_rows("battery_readings") == 0


def test_repository_rejects_unknown_table_names(tmp_path):
    repository = SQLiteRepository(tmp_path / "history.sqlite3")

    try:
        repository.fetch_latest("device_info")
    except ValueError:
        pass
    else:
        raise AssertionError("Expected unknown history table to be rejected")


def test_cached_startup_inventory_is_not_duplicated(tmp_path):
    repository = SQLiteRepository(tmp_path / "history.sqlite3")
    snapshot = make_snapshot()
    repository.record_snapshot(snapshot)
    repository.record_snapshot(replace(snapshot, startup_apps_updated=False))

    assert repository.count_rows("startup_applications") == 1
