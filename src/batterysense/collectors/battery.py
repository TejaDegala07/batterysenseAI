"""Battery readings from psutil and the Windows root\\wmi provider."""

from __future__ import annotations

import logging
import platform
import time

import psutil

from batterysense.models import BatteryReading

logger = logging.getLogger(__name__)


def _first_row(connection: object, class_name: str) -> object | None:
    try:
        rows = getattr(connection, class_name)()
        return rows[0] if rows else None
    except Exception as exc:  # WMI providers vary by hardware/firmware.
        logger.debug("WMI %s unavailable: %s", class_name, exc)
        return None


class BatteryCollector:
    """Collect actual battery values; unsupported provider fields remain None."""

    def __init__(self, static_refresh_seconds: int = 300) -> None:
        self.static_refresh_seconds = static_refresh_seconds
        self._next_static_refresh = 0.0
        self._static_values: dict[str, int | None] = {}

    def collect(self) -> BatteryReading:
        result = BatteryReading()
        try:
            battery = psutil.sensors_battery()
        except Exception as exc:
            logger.warning("Unable to read battery via psutil: %s", exc)
            battery = None
        if battery is not None:
            result.percent = float(battery.percent) if battery.percent is not None else None
            result.plugged = bool(battery.power_plugged) if battery.power_plugged is not None else None
            if battery.secsleft >= 0:
                result.seconds_left = int(battery.secsleft)
        if platform.system() != "Windows":
            return result

        try:
            import wmi

            connection = wmi.WMI(namespace=r"root\wmi")
            status = _first_row(connection, "BatteryStatus")
            if status is not None:
                rate = getattr(status, "Rate", None)
                voltage = getattr(status, "Voltage", None)
                power_online = getattr(status, "PowerOnline", None)
                result.rate_mw = int(rate) if rate is not None else None
                result.voltage_mv = int(voltage) if voltage is not None else None
                if result.plugged is None and power_online is not None:
                    result.plugged = bool(power_online)
            if time.monotonic() >= self._next_static_refresh:
                values = {
                    "design_capacity_mwh": ("BatteryStaticData", "DesignedCapacity"),
                    "full_charge_capacity_mwh": (
                        "BatteryFullChargedCapacity",
                        "FullChargedCapacity",
                    ),
                    "cycle_count": ("BatteryCycleCount", "CycleCount"),
                }
                for field, (class_name, property_name) in values.items():
                    row = _first_row(connection, class_name)
                    value = getattr(row, property_name, None) if row is not None else None
                    try:
                        self._static_values[field] = int(value) if value is not None else None
                    except (TypeError, ValueError):
                        self._static_values[field] = None
                self._next_static_refresh = time.monotonic() + self.static_refresh_seconds
        except Exception as exc:
            logger.debug("Windows battery WMI data unavailable: %s", exc)
        for field, value in self._static_values.items():
            setattr(result, field, value)
        if result.design_capacity_mwh and result.full_charge_capacity_mwh:
            if result.design_capacity_mwh > 0:
                result.health_percent = round(
                    result.full_charge_capacity_mwh / result.design_capacity_mwh * 100.0, 2
                )
        return result
