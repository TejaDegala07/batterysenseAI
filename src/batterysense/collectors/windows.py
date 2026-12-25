"""Best-effort, read-only Windows WMI/registry inventory collectors."""

from __future__ import annotations

import logging
import os
import platform
import re
import subprocess
from pathlib import Path

from batterysense.models import DeviceInfo, StartupApplication

logger = logging.getLogger(__name__)


def _wmi_rows(namespace: str, class_name: str) -> list[object]:
    try:
        import wmi

        connection = wmi.WMI(namespace=namespace)
        return list(getattr(connection, class_name)())
    except Exception as exc:
        logger.debug("WMI provider %s\\%s unavailable: %s", namespace, class_name, exc)
        return []


class WindowsInventoryCollector:
    """Collect relatively static host, display, thermal, power, and startup data."""

    def collect_device(self) -> DeviceInfo:
        manufacturer = model = None
        if platform.system() == "Windows":
            rows = _wmi_rows("root\\cimv2", "Win32_ComputerSystem")
            if rows:
                manufacturer = getattr(rows[0], "Manufacturer", None)
                model = getattr(rows[0], "Model", None)
        return DeviceInfo(
            manufacturer=str(manufacturer).strip() if manufacturer else None,
            model=str(model).strip() if model else None,
            os_version=platform.platform(),
        )

    def collect_static_metrics(self) -> dict[str, object | None]:
        metrics: dict[str, object | None] = {
            "thermal_zone_celsius": None,
            "screen_brightness_percent": None,
            "power_mode": None,
        }
        if platform.system() != "Windows":
            return metrics
        thermal = _wmi_rows("root\\wmi", "MSAcpi_ThermalZoneTemperature")
        if thermal:
            raw = getattr(thermal[0], "CurrentTemperature", None)
            if raw is not None:
                try:
                    metrics["thermal_zone_celsius"] = round(int(raw) / 10.0 - 273.15, 2)
                except (TypeError, ValueError):
                    pass
        brightness = _wmi_rows("root\\wmi", "WmiMonitorBrightness")
        if brightness:
            value = getattr(brightness[0], "CurrentBrightness", None)
            if value is not None:
                try:
                    metrics["screen_brightness_percent"] = int(value)
                except (TypeError, ValueError):
                    pass
        try:
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            result = subprocess.run(
                ["powercfg", "/getactivescheme"],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
                creationflags=flags,
            )
            if result.returncode == 0:
                output = (result.stdout or "").strip()
                match = re.search(r"\(([^()]*)\)\s*$", output)
                metrics["power_mode"] = match.group(1).strip() if match else (output or None)
        except (OSError, subprocess.SubprocessError) as exc:
            logger.debug("Active Windows power scheme unavailable: %s", exc)
        return metrics

    def collect_startup_applications(self) -> list[StartupApplication]:
        if platform.system() != "Windows":
            return []
        try:
            import winreg
        except ImportError:
            logger.warning("Windows registry access unavailable; startup inventory is empty")
            return []

        approval = _startup_approval_states(winreg)
        entries: dict[tuple[str, str], StartupApplication] = {}
        run_paths = (
            (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", "HKCU Run"),
            (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\RunOnce", "HKCU RunOnce"),
            (winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Run", "HKLM Run"),
            (winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\RunOnce", "HKLM RunOnce"),
        )
        for hive, registry_path, source in run_paths:
            try:
                with winreg.OpenKey(hive, registry_path) as key:
                    index = 0
                    while True:
                        try:
                            name, command, _kind = winreg.EnumValue(key, index)
                        except OSError:
                            break
                        index += 1
                        key_name = str(name).casefold()
                        entries[(source.casefold(), key_name)] = StartupApplication(
                            name=str(name),
                            command=str(command),
                            source=source,
                            enabled=approval.get(key_name),
                        )
            except OSError:
                continue

        appdata = os.environ.get("APPDATA")
        program_data = os.environ.get("PROGRAMDATA")
        folders = []
        if appdata:
            folders.append(Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup")
        if program_data:
            folders.append(Path(program_data) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup")
        for folder in folders:
            try:
                for path in folder.iterdir():
                    if path.is_file():
                        name = path.name
                        entries[(str(folder).casefold(), name.casefold())] = StartupApplication(
                            name=name,
                            command=str(path),
                            source=f"Startup folder: {folder}",
                            enabled=approval.get(name.casefold()),
                        )
            except OSError:
                continue

        return sorted(entries.values(), key=lambda item: (item.name.casefold(), item.source.casefold()))


def _startup_approval_states(winreg: object) -> dict[str, bool]:
    """Read Task Manager's StartupApproved state without changing the registry."""
    states: dict[str, bool] = {}
    hives = (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE)
    subkeys = (
        r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run",
        r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run32",
        r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\StartupFolder",
    )
    for hive in hives:
        for subkey in subkeys:
            try:
                with winreg.OpenKey(hive, subkey) as key:
                    index = 0
                    while True:
                        try:
                            name, value, _kind = winreg.EnumValue(key, index)
                        except OSError:
                            break
                        index += 1
                        if isinstance(value, (bytes, bytearray)) and value:
                            # Windows stores state in the first byte; leave unknown values unknown.
                            if value[0] == 0x02:
                                states[str(name).casefold()] = True
                            elif value[0] in (0x03, 0x06):
                                states[str(name).casefold()] = False
            except OSError:
                continue
    return states
