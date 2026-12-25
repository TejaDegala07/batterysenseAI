"""Low-overhead background sampling with explicit start/pause/resume/stop controls."""

from __future__ import annotations

import logging
import os
import gc
import threading
import time
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Callable

from batterysense.collectors.facade import CollectionCancelled, TelemetryCollector
from batterysense.database.repository import SQLiteRepository
from batterysense.models import MonitorSnapshot

logger = logging.getLogger(__name__)


class MonitorState(str, Enum):
    STOPPED = "stopped"
    RUNNING = "running"
    PAUSED = "paused"
    STOPPING = "stopping"


class MonitoringService:
    """Run collectors on a daemon worker; pause/stop never interrupt a write mid-transaction."""

    def __init__(
        self,
        collector: TelemetryCollector,
        repository: SQLiteRepository,
        interval_seconds: int = 30,
        retention_days: int = 90,
        on_snapshot: Callable[[MonitorSnapshot], None] | None = None,
    ) -> None:
        if interval_seconds < 5:
            raise ValueError("interval_seconds must be at least 5")
        if retention_days < 1:
            raise ValueError("retention_days must be at least 1")
        self.collector = collector
        self.repository = repository
        self.interval_seconds = interval_seconds
        self.retention_days = retention_days
        self.on_snapshot = on_snapshot
        self._condition = threading.Condition()
        self._cancel_event = threading.Event()
        self._stop_requested = False
        self._paused = False
        self._state = MonitorState.STOPPED
        self._thread: threading.Thread | None = None

    @property
    def state(self) -> MonitorState:
        with self._condition:
            return self._state

    def start(self) -> None:
        with self._condition:
            if self._thread is not None and self._thread.is_alive():
                if self._paused:
                    self._paused = False
                    self._state = MonitorState.RUNNING
                    self._condition.notify_all()
                return
            self._stop_requested = False
            self._cancel_event.clear()
            self._paused = False
            self._state = MonitorState.RUNNING
            self._thread = threading.Thread(target=self._run, name="BatterySenseMonitor", daemon=True)
            self._thread.start()

    def pause(self) -> None:
        with self._condition:
            if self._state == MonitorState.RUNNING:
                self._paused = True
                self._state = MonitorState.PAUSED
                self._condition.notify_all()

    def resume(self) -> None:
        with self._condition:
            if self._state == MonitorState.PAUSED:
                self._paused = False
                self._state = MonitorState.RUNNING
                self._condition.notify_all()

    def stop(self, timeout: float | None = 10.0) -> bool:
        with self._condition:
            thread = self._thread
            if thread is None:
                self._state = MonitorState.STOPPED
                return True
            self._stop_requested = True
            self._cancel_event.set()
            self._paused = False
            self._state = MonitorState.STOPPING
            self._condition.notify_all()
        if thread is threading.current_thread():
            return False
        thread.join(timeout)
        stopped = not thread.is_alive()
        if stopped:
            with self._condition:
                self._thread = None
                self._state = MonitorState.STOPPED
        return stopped

    def _run(self) -> None:
        pythoncom = None
        if os.name == "nt":
            try:
                import pythoncom as com_runtime

                com_runtime.CoInitialize()
                pythoncom = com_runtime
            except Exception:
                logger.exception("Unable to initialize COM for the monitoring worker")
        try:
            self._run_loop()
        finally:
            if pythoncom is not None:
                try:
                    gc.collect()
                    pythoncom.CoUninitialize()
                except Exception:
                    logger.exception("Unable to release COM on the monitoring worker")
            with self._condition:
                self._state = MonitorState.STOPPED

    def _run_loop(self) -> None:
        next_retention = 0.0
        while True:
            with self._condition:
                while self._paused and not self._stop_requested:
                    self._condition.wait()
                if self._stop_requested:
                    break
            try:
                snapshot = self.collector.collect(self._cancel_event)
                self.repository.record_snapshot(snapshot)
                if self.on_snapshot is not None:
                    try:
                        self.on_snapshot(snapshot)
                    except Exception:
                        logger.exception("Snapshot callback failed")
                now = time.monotonic()
                if now >= next_retention:
                    cutoff = datetime.now(timezone.utc) - timedelta(days=self.retention_days)
                    self.repository.prune_before(cutoff)
                    next_retention = now + 24 * 60 * 60
            except CollectionCancelled:
                break
            except Exception:
                logger.exception("Monitoring sample failed; the next cycle will retry")
            with self._condition:
                if not self._stop_requested and not self._paused:
                    self._condition.wait(timeout=self.interval_seconds)
