"""Combine independent collectors and refresh slow Windows inventory on a longer cadence."""

from __future__ import annotations

import logging
import platform
import threading
import time

from batterysense.collectors.battery import BatteryCollector
from batterysense.collectors.processes import ProcessCollector
from batterysense.collectors.system import SystemCollector
from batterysense.collectors.windows import WindowsInventoryCollector
from batterysense.models import MonitorSnapshot, utc_now_iso

logger = logging.getLogger(__name__)


class CollectionCancelled(Exception):
    """Raised when monitoring is shutting down before a full sample is assembled."""


class TelemetryCollector:
    def __init__(self, static_refresh_seconds: int = 300) -> None:
        if platform.system() == "Windows":
            try:
                # The WMI package creates a module-global COM proxy during import.
                # Import here, before sampling starts on its worker thread.
                import wmi  # noqa: F401
            except Exception as exc:
                logger.warning("Windows WMI provider could not be initialized: %s", exc)
        self.battery = BatteryCollector(static_refresh_seconds)
        self.system = SystemCollector()
        self.processes = ProcessCollector()
        self.windows = WindowsInventoryCollector()
        self.static_refresh_seconds = static_refresh_seconds
        self._next_static_refresh = 0.0
        self._device = None
        self._static_metrics: dict[str, object | None] = {}
        self._static_recorded_at: str | None = None
        self._startup_apps = None

    def collect(self, cancel_event: threading.Event | None = None) -> MonitorSnapshot:
        def check_cancelled() -> None:
            if cancel_event is not None and cancel_event.is_set():
                raise CollectionCancelled

        check_cancelled()
        now = time.monotonic()
        startup_to_persist = None
        if now >= self._next_static_refresh:
            try:
                self._device = self.windows.collect_device()
                self._static_metrics = self.windows.collect_static_metrics()
                self._startup_apps = self.windows.collect_startup_applications()
                self._static_recorded_at = utc_now_iso()
                startup_to_persist = self._startup_apps
            except Exception:
                logger.exception("Static inventory refresh failed")
            self._next_static_refresh = now + self.static_refresh_seconds
        check_cancelled()
        battery = self.battery.collect()
        check_cancelled()
        system = self.system.collect()
        for field, value in self._static_metrics.items():
            setattr(system, field, value)
        system.static_recorded_at = self._static_recorded_at
        if self._device is not None:
            system.manufacturer = self._device.manufacturer
            system.model = self._device.model
            system.os_version = self._device.os_version
        processes = self.processes.collect(cancel_event)
        check_cancelled()
        return MonitorSnapshot(
            battery=battery,
            system=system,
            processes=processes,
            device=self._device,
            startup_apps=self._startup_apps,
            startup_apps_updated=startup_to_persist is not None,
        )
