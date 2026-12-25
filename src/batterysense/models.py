"""Typed records shared by collectors, monitor, and SQLite repository."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from uuid import uuid4


def utc_now_iso() -> str:
    """Return an ISO-8601 UTC timestamp with an explicit UTC offset."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass(slots=True)
class BatteryReading:
    recorded_at: str = field(default_factory=utc_now_iso)
    percent: float | None = None
    plugged: bool | None = None
    seconds_left: int | None = None
    design_capacity_mwh: int | None = None
    full_charge_capacity_mwh: int | None = None
    health_percent: float | None = None
    cycle_count: int | None = None
    rate_mw: int | None = None
    voltage_mv: int | None = None


@dataclass(slots=True)
class SystemReading:
    recorded_at: str = field(default_factory=utc_now_iso)
    static_recorded_at: str | None = None
    cpu_percent: float | None = None
    memory_percent: float | None = None
    memory_used_bytes: int | None = None
    memory_total_bytes: int | None = None
    gpu_percent: float | None = None
    gpu_source: str | None = None
    thermal_zone_celsius: float | None = None
    screen_brightness_percent: int | None = None
    power_mode: str | None = None
    uptime_seconds: int | None = None
    manufacturer: str | None = None
    model: str | None = None
    os_version: str | None = None


@dataclass(slots=True)
class ProcessReading:
    recorded_at: str
    pid: int
    name: str | None
    cpu_percent: float | None
    memory_percent: float | None
    memory_rss_bytes: int | None
    has_visible_window: bool | None = None
    process_created_at: str | None = None


@dataclass(slots=True)
class StartupApplication:
    name: str
    command: str | None
    source: str
    enabled: bool | None


@dataclass(slots=True)
class DeviceInfo:
    manufacturer: str | None
    model: str | None
    os_version: str | None


@dataclass(slots=True)
class MonitorSnapshot:
    battery: BatteryReading
    system: SystemReading
    processes: list[ProcessReading]
    device: DeviceInfo | None = None
    startup_apps: list[StartupApplication] | None = None
    startup_apps_updated: bool = False
    sample_id: str = field(default_factory=lambda: str(uuid4()))
