"""Lightweight system-resource sampling; no GPU or temperature values are inferred."""

from __future__ import annotations

import logging
import time

import psutil

from batterysense.models import SystemReading

logger = logging.getLogger(__name__)


class SystemCollector:
    """Collect CPU/RAM and uptime at the configured monitoring cadence."""

    def __init__(self) -> None:
        self._cpu_primed = False

    def collect(self) -> SystemReading:
        reading = SystemReading()
        try:
            cpu = psutil.cpu_percent(interval=None)
            if self._cpu_primed:
                reading.cpu_percent = float(cpu)
            else:
                # psutil documents the first non-blocking sample as meaningless.
                self._cpu_primed = True
        except Exception as exc:
            logger.warning("Unable to read CPU utilization: %s", exc)
        try:
            memory = psutil.virtual_memory()
            reading.memory_percent = float(memory.percent)
            reading.memory_used_bytes = int(memory.used)
            reading.memory_total_bytes = int(memory.total)
        except Exception as exc:
            logger.warning("Unable to read memory utilization: %s", exc)
        try:
            reading.uptime_seconds = max(0, int(time.time() - psutil.boot_time()))
        except Exception as exc:
            logger.warning("Unable to read system uptime: %s", exc)
        # Windows GPU engine WMI enumeration can take tens of seconds on real devices.
        # Keep the default sampler lightweight until a bounded provider is available.
        reading.gpu_percent = None
        return reading
