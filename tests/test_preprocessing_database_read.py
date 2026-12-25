import sqlite3

from batterysense.preprocessing.pipeline import read_local_telemetry


def test_read_local_telemetry_handles_database_with_missing_optional_tables(tmp_path):
    path = tmp_path / "partial.sqlite3"
    with sqlite3.connect(path) as connection:
        connection.execute(
            "CREATE TABLE battery_readings(id INTEGER PRIMARY KEY, recorded_at TEXT, percent REAL)"
        )
        connection.execute(
            "INSERT INTO battery_readings(recorded_at, percent) VALUES(?, ?)",
            ("2026-01-01T00:00:00+00:00", 50.0),
        )

    tables = read_local_telemetry(path)

    assert len(tables["battery_readings"]) == 1
    assert tables["system_readings"].empty
    assert tables["application_usage"].empty
    assert tables["startup_applications"].empty


def test_read_local_telemetry_handles_absent_database(tmp_path):
    tables = read_local_telemetry(tmp_path / "does-not-exist.sqlite3")

    assert all(frame.empty for frame in tables.values())
