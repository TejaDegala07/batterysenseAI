"""Read-only per-process activity snapshots (CPU/RAM are not power measurements)."""

from __future__ import annotations

import ctypes
import logging
import platform
import threading
import time
from ctypes import wintypes
from datetime import datetime, timezone

import psutil

from batterysense.models import ProcessReading, utc_now_iso

logger = logging.getLogger(__name__)


def _visible_window_pids() -> set[int] | None:
    """Return PIDs with visible top-level windows on Windows, otherwise None."""
    if platform.system() != "Windows":
        return None
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        visible: set[int] = set()
        callback_type = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

        def visit(hwnd: int, _lparam: int) -> bool:
            if user32.IsWindowVisible(hwnd):
                pid = wintypes.DWORD()
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                if pid.value:
                    visible.add(int(pid.value))
            return True

        user32.EnumWindows(callback_type(visit), 0)
        return visible
    except Exception as exc:
        logger.debug("Visible-window process classification unavailable: %s", exc)
        return None


class ProcessCollector:
    """Sample process CPU time deltas and resident memory without reading command lines."""

    def __init__(self) -> None:
        self._previous: dict[tuple[int, float], tuple[float, float]] = {}
        self._logical_cpus = max(1, psutil.cpu_count(logical=True) or 1)

    def collect(self, cancel_event: threading.Event | None = None) -> list[ProcessReading]:
        now = time.perf_counter()
        recorded_at = utc_now_iso()
        visible_pids = _visible_window_pids()
        try:
            total_memory = int(psutil.virtual_memory().total)
        except Exception:
            total_memory = 0
        current: dict[tuple[int, float], tuple[float, float]] = {}
        readings: list[ProcessReading] = []
        try:
            processes = psutil.process_iter(
                attrs=["pid", "name", "create_time", "cpu_times", "memory_info"]
            )
            for process in processes:
                if cancel_event is not None and cancel_event.is_set():
                    break
                try:
                    with process.oneshot():
                        pid = int(process.info["pid"])
                        if pid <= 0:
                            continue
                        name = process.info.get("name")
                        created = float(process.info.get("create_time") or 0.0)
                        identity = (pid, created)
                        cpu_times = process.info.get("cpu_times")
                        if cpu_times is None:
                            continue
                        cpu_seconds = float(cpu_times.user + cpu_times.system)
                        memory_info = process.info.get("memory_info")
                        if memory_info is None:
                            continue
                        memory_rss = int(memory_info.rss)
                        previous = self._previous.get(identity)
                        cpu_percent = None
                        if previous is not None:
                            previous_cpu, previous_time = previous
                            elapsed = now - previous_time
                            if elapsed > 0:
                                cpu_percent = max(
                                    0.0,
                                    min(100.0, (cpu_seconds - previous_cpu) / elapsed / self._logical_cpus * 100.0),
                                )
                        current[identity] = (cpu_seconds, now)
                        memory_percent = (memory_rss / total_memory * 100.0) if total_memory else None
                        readings.append(
                            ProcessReading(
                                recorded_at=recorded_at,
                                pid=pid,
                                name=str(name) if name else None,
                                cpu_percent=round(cpu_percent, 2) if cpu_percent is not None else None,
                                memory_percent=round(memory_percent, 4) if memory_percent is not None else None,
                                memory_rss_bytes=memory_rss,
                                has_visible_window=(pid in visible_pids) if visible_pids is not None else None,
                                process_created_at=(
                                    datetime.fromtimestamp(created, timezone.utc).isoformat(timespec="seconds")
                                    if created > 0 else None
                                ),
                            )
                        )
                except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                    continue
                except Exception as exc:
                    logger.debug("Skipping process %s: %s", getattr(process, "pid", "?"), exc)
        except Exception as exc:
            logger.warning("Unable to enumerate processes: %s", exc)
        self._previous = current
        return readings
