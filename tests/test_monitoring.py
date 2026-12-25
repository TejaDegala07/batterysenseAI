import threading
import time

from batterysense.database.repository import SQLiteRepository
from batterysense.models import BatteryReading, MonitorSnapshot, SystemReading
from batterysense.monitoring.service import MonitorState, MonitoringService


class FakeCollector:
    def __init__(self):
        self.calls = 0
        self.lock = threading.Lock()

    def collect(self, cancel_event=None):
        with self.lock:
            self.calls += 1
        return MonitorSnapshot(BatteryReading(percent=50.0), SystemReading(), [])


def test_monitor_start_pause_resume_stop(tmp_path):
    collector = FakeCollector()
    received = []
    sample_event = threading.Event()

    def on_snapshot(snapshot):
        received.append(snapshot)
        sample_event.set()

    repository = SQLiteRepository(tmp_path / "monitor.sqlite3")
    service = MonitoringService(collector, repository, interval_seconds=5, on_snapshot=on_snapshot)

    service.start()
    assert sample_event.wait(2)
    assert service.state == MonitorState.RUNNING
    sample_event.clear()
    service.pause()
    assert service.state == MonitorState.PAUSED
    initial_count = repository.count_rows("battery_readings")

    # The next scheduled interval is five seconds; verify pause does not take another sample.
    assert not sample_event.wait(0.1)
    assert repository.count_rows("battery_readings") == initial_count

    service.resume()
    assert sample_event.wait(2)
    assert service.state == MonitorState.RUNNING
    assert service.stop(timeout=2)
    assert service.state == MonitorState.STOPPED


def test_stop_cancels_a_long_running_collection(tmp_path):
    entered = threading.Event()

    class SlowCollector:
        def collect(self, cancel_event):
            entered.set()
            while not cancel_event.wait(0.01):
                time.sleep(0.01)
            from batterysense.collectors.facade import CollectionCancelled

            raise CollectionCancelled

    service = MonitoringService(
        SlowCollector(),
        SQLiteRepository(tmp_path / "cancel.sqlite3"),
        interval_seconds=5,
    )
    service.start()
    assert entered.wait(1)

    assert service.stop(timeout=1)
    assert service.state == MonitorState.STOPPED
