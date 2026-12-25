from __future__ import annotations

from types import SimpleNamespace

from batterysense.collectors import battery, processes, system, windows


def test_battery_collector_uses_psutil_values_and_leaves_windows_fields_unavailable(monkeypatch):
    monkeypatch.setattr(
        battery.psutil,
        "sensors_battery",
        lambda: SimpleNamespace(percent=73.5, power_plugged=False, secsleft=1800),
    )
    monkeypatch.setattr(battery.platform, "system", lambda: "Linux")

    reading = battery.BatteryCollector().collect()

    assert reading.percent == 73.5
    assert reading.plugged is False
    assert reading.seconds_left == 1800
    assert reading.design_capacity_mwh is None
    assert reading.health_percent is None


def test_system_collector_discards_first_nonblocking_cpu_sample(monkeypatch):
    monkeypatch.setattr(system.psutil, "cpu_percent", lambda interval=None: 91.0)
    monkeypatch.setattr(
        system.psutil,
        "virtual_memory",
        lambda: SimpleNamespace(percent=42.0, used=420, total=1000),
    )
    monkeypatch.setattr(system.psutil, "boot_time", lambda: 1000.0)
    monkeypatch.setattr(system.time, "time", lambda: 2000.0)
    collector = system.SystemCollector()

    first = collector.collect()
    second = collector.collect()

    assert first.cpu_percent is None
    assert second.cpu_percent == 91.0
    assert second.memory_percent == 42.0
    assert second.memory_used_bytes == 420
    assert second.uptime_seconds == 1000
    assert second.gpu_percent is None


def test_process_collector_returns_local_activity_records():
    readings = processes.ProcessCollector().collect()

    assert isinstance(readings, list)
    assert all(item.pid > 0 for item in readings)
    assert all(item.memory_rss_bytes is None or item.memory_rss_bytes >= 0 for item in readings)
    assert all(not hasattr(item, "power_watts") for item in readings)


def test_windows_inventory_gracefully_reports_unavailable_off_windows(monkeypatch):
    monkeypatch.setattr(windows.platform, "system", lambda: "Linux")
    collector = windows.WindowsInventoryCollector()

    device = collector.collect_device()
    metrics = collector.collect_static_metrics()
    startup = collector.collect_startup_applications()

    assert device.model is None
    assert all(value is None for value in metrics.values())
    assert startup == []
