import sqlite3

from batterysense.database.repository import SQLiteRepository


def test_legacy_phase1_database_migrates_without_losing_rows(tmp_path):
    path = tmp_path / "legacy.sqlite3"
    with sqlite3.connect(path) as connection:
        connection.execute(
            "CREATE TABLE battery_readings(id INTEGER PRIMARY KEY, recorded_at TEXT NOT NULL, percent REAL)"
        )
        connection.execute(
            "CREATE TABLE system_readings(id INTEGER PRIMARY KEY, recorded_at TEXT NOT NULL, cpu_percent REAL)"
        )
        connection.execute(
            "CREATE TABLE application_usage(id INTEGER PRIMARY KEY, recorded_at TEXT NOT NULL, pid INTEGER)"
        )
        connection.execute(
            "INSERT INTO battery_readings(recorded_at, percent) VALUES(?, ?)",
            ("2026-01-01T00:00:00+00:00", 57.0),
        )

    repository = SQLiteRepository(path)

    with sqlite3.connect(path) as connection:
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        battery_columns = {row[1] for row in connection.execute("PRAGMA table_info(battery_readings)")}
        system_columns = {row[1] for row in connection.execute("PRAGMA table_info(system_readings)")}
        app_columns = {row[1] for row in connection.execute("PRAGMA table_info(application_usage)")}
        saved_percent = connection.execute("SELECT percent FROM battery_readings").fetchone()[0]

    assert version == 4
    assert "sample_id" in battery_columns
    assert {"sample_id", "static_recorded_at", "gpu_source"}.issubset(system_columns)
    assert "sample_id" in app_columns
    assert "process_created_at" in app_columns
    assert saved_percent == 57.0
    assert repository.count_rows("battery_readings") == 1
