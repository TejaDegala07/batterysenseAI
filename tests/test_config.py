from batterysense.config import Settings


def test_settings_load_defaults_and_custom_database_path(tmp_path):
    config = tmp_path / "settings.toml"
    config.write_text(
        '[monitoring]\ninterval_seconds = 30\nstatic_refresh_seconds = 300\n'
        '[storage]\ndatabase_path = "history.sqlite3"\nretention_days = 7\n'
        '[logging]\nlevel = "DEBUG"\n',
        encoding="utf-8",
    )

    settings = Settings.load(config)

    assert settings.interval_seconds == 30
    assert settings.static_refresh_seconds == 300
    assert settings.database_path == config.parent / "history.sqlite3"
    assert settings.retention_days == 7
    assert settings.log_level == "DEBUG"


def test_settings_reject_too_frequent_sampling(tmp_path):
    config = tmp_path / "invalid.toml"
    config.write_text(
        '[monitoring]\ninterval_seconds = 2\nstatic_refresh_seconds = 300\n'
        '[storage]\nretention_days = 30\n',
        encoding="utf-8",
    )

    try:
        Settings.load(config)
    except ValueError as exc:
        assert "at least 5" in str(exc)
    else:
        raise AssertionError("Expected invalid sampling interval to be rejected")
