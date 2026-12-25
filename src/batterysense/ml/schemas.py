"""Shared constants, sufficiency thresholds, and JSON-friendly helpers for Phase 3 ML."""

from __future__ import annotations

from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any

import numpy as np

from batterysense.config import user_data_dir

# Minimum data requirements to avoid overfitting or unsupported claims.
MIN_RUNTIME_SESSIONS = 2
MIN_RUNTIME_ROWS = 20
MIN_HEALTH_OBSERVATIONS = 10
MIN_HEALTH_SPAN_DAYS = 7.0
MIN_ANOMALY_ROWS = 20
MIN_APP_CORRELATION_ROWS = 10

MODEL_SCHEMA_VERSION = "1.0"

# Features permitted for runtime prediction (never include target or future-derived columns).
RUNTIME_NUMERIC_FEATURES: tuple[str, ...] = (
    "percent",
    "cpu_percent",
    "memory_percent",
    "gpu_percent",
    "thermal_zone_celsius",
    "screen_brightness_percent",
    "uptime_seconds",
    "cpu_percent_rolling_mean",
    "memory_percent_rolling_mean",
    "process_cpu_percent_sum",
    "process_memory_percent_mean",
    "process_count",
    "background_process_count",
    "discharge_rate_percent_per_hour",
)
RUNTIME_CATEGORICAL_FEATURES: tuple[str, ...] = ("power_mode",)
RUNTIME_TARGET_COLUMN = "remaining_discharge_seconds_observed"
RUNTIME_PARTIAL_TARGET_COLUMN = "remaining_discharge_seconds_partial_est"
DEFAULT_ENDPOINT_PERCENT = 5.0
MIN_PARTIAL_SOC_DROP_PERCENT = 5.0

ANOMALY_NUMERIC_FEATURES: tuple[str, ...] = (
    "discharge_rate_percent_per_hour",
    "rate_mw",
    "cpu_percent",
    "memory_percent",
    "screen_brightness_percent",
    "process_cpu_percent_sum",
    "process_memory_percent_mean",
    "background_process_count",
)


def default_model_dir() -> Path:
    """Return the local directory used to store trained Joblib artifacts and reports."""
    return user_data_dir() / "models"


def format_duration_hours_minutes(seconds: float | None) -> tuple[int | None, int | None, str | None]:
    """Convert non-negative seconds into (hours, minutes, human_readable_text)."""
    if seconds is None:
        return None, None, None
    try:
        value = float(seconds)
    except (TypeError, ValueError):
        return None, None, None
    if not np.isfinite(value) or value < 0:
        return None, None, None
    total_minutes = int(round(value / 60.0))
    hours, minutes = divmod(total_minutes, 60)
    return hours, minutes, f"{hours}h {minutes:02d}m"


def json_safe(value: Any) -> Any:
    """Recursively convert dataclasses, NumPy scalars, and Paths into JSON-serializable values."""
    if is_dataclass(value) and not isinstance(value, type):
        return json_safe(asdict(value))
    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(item) for item in value]
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, np.generic):
        py_val = value.item()
        if isinstance(py_val, float) and not np.isfinite(py_val):
            return None
        return py_val
    if isinstance(value, float) and not np.isfinite(value):
        return None
    return value
