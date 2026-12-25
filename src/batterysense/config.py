"""Load monitoring settings and keep writable application data in the user profile."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path


APP_DIR_NAME = "BatterySense"


def user_data_dir() -> Path:
    """Return a per-user data directory without requiring elevated permissions."""
    root = os.environ.get("LOCALAPPDATA")
    if root:
        return Path(root) / APP_DIR_NAME
    return Path.home() / ".local" / "share" / APP_DIR_NAME


@dataclass(frozen=True, slots=True)
class Settings:
    interval_seconds: int = 30
    static_refresh_seconds: int = 300
    database_path: Path | None = None
    retention_days: int = 90
    log_level: str = "INFO"
    discharge_endpoint_percent: float = 5.0
    min_partial_soc_drop_percent: float = 5.0
    auto_retrain: bool = True
    min_new_rows_for_retrain: int = 10

    @classmethod
    def load(cls, config_path: Path | None = None) -> "Settings":
        path = config_path or user_data_dir() / "config.toml"
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            bundled = Path(__file__).resolve().parents[2] / "config" / "default.toml"
            if bundled.exists():
                path.write_bytes(bundled.read_bytes())
            else:
                path.write_text(
                    "[monitoring]\ninterval_seconds = 30\nstatic_refresh_seconds = 300\n"
                    "[ml]\ndischarge_endpoint_percent = 5.0\nmin_partial_soc_drop_percent = 5.0\n"
                    "auto_retrain = true\nmin_new_rows_for_retrain = 10\n"
                    "[storage]\ndatabase_path = \"\"\nretention_days = 90\n"
                    "[logging]\nlevel = \"INFO\"\n",
                    encoding="utf-8",
                )
        with path.open("rb") as stream:
            raw = tomllib.load(stream)
        monitoring = raw.get("monitoring", {})
        ml_cfg = raw.get("ml", {})
        storage = raw.get("storage", {})
        logging = raw.get("logging", {})
        interval = int(monitoring.get("interval_seconds", 30))
        static_interval = int(monitoring.get("static_refresh_seconds", 300))
        retention = int(storage.get("retention_days", 90))
        endpoint_percent = float(ml_cfg.get("discharge_endpoint_percent", 5.0))
        min_partial_drop = float(ml_cfg.get("min_partial_soc_drop_percent", 5.0))
        auto_retrain = bool(ml_cfg.get("auto_retrain", True))
        min_new_rows = int(ml_cfg.get("min_new_rows_for_retrain", 10))
        if interval < 5:
            raise ValueError("monitoring.interval_seconds must be at least 5")
        if static_interval < interval:
            raise ValueError("monitoring.static_refresh_seconds cannot be shorter than the sample interval")
        if retention < 1:
            raise ValueError("storage.retention_days must be at least 1")
        if not 0.0 <= endpoint_percent <= 50.0:
            raise ValueError("ml.discharge_endpoint_percent must be between 0 and 50")
        if min_partial_drop < 1.0:
            raise ValueError("ml.min_partial_soc_drop_percent must be at least 1.0")
        if min_new_rows < 1:
            raise ValueError("ml.min_new_rows_for_retrain must be at least 1")
        db_value = str(storage.get("database_path", "")).strip()
        db_path = Path(db_value).expanduser() if db_value else user_data_dir() / "batterysense.sqlite3"
        if db_value and not db_path.is_absolute():
            db_path = path.parent / db_path
        level = str(logging.get("level", "INFO")).upper()
        if level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError("logging.level must be a standard Python logging level")
        return cls(
            interval,
            static_interval,
            db_path,
            retention,
            level,
            endpoint_percent,
            min_partial_drop,
            auto_retrain,
            min_new_rows,
        )
