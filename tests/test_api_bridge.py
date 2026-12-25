from __future__ import annotations

import json
import threading
from datetime import datetime, timedelta, timezone
from urllib.request import Request, urlopen

from batterysense.api.server import BatterySenseBridge, build_history_payload, create_server, enrich_advisor_payload
from batterysense.api.state import UISettingsStore, filter_alerts_by_preferences
from batterysense.config import Settings
from batterysense.database.repository import SQLiteRepository
from batterysense.models import BatteryReading, MonitorSnapshot, ProcessReading, StartupApplication, SystemReading


def _seed_db(db_path):
    repo = SQLiteRepository(db_path)
    base = datetime.now(timezone.utc) - timedelta(minutes=30)
    for i in range(6):
        ts = (base + timedelta(minutes=i * 5)).isoformat(timespec="seconds")
        repo.record_snapshot(
            MonitorSnapshot(
                battery=BatteryReading(
                    recorded_at=ts,
                    percent=90.0 - i * 2.0,
                    plugged=(i == 0),
                    design_capacity_mwh=50000,
                    full_charge_capacity_mwh=45000,
                    health_percent=90.0,
                    rate_mw=8500,
                ),
                system=SystemReading(
                    recorded_at=ts,
                    cpu_percent=20.0 + i * 3.0,
                    memory_percent=50.0 + i,
                    power_mode="Balanced",
                ),
                processes=[
                    ProcessReading(
                        recorded_at=ts,
                        pid=123,
                        name="browser.exe",
                        cpu_percent=12.0,
                        memory_percent=8.0,
                        memory_rss_bytes=500 * 1024 * 1024,
                        has_visible_window=True,
                    )
                ],
                startup_apps=[
                    StartupApplication(name="Windows Security", command="sec.exe", source="HKLM_Run", enabled=True),
                    StartupApplication(name="Discord", command="discord.exe", source="HKCU_Run", enabled=True),
                ],
                startup_apps_updated=(i == 0),
            )
        )


def test_build_history_payload_uses_real_sqlite_records(tmp_path):
    db_path = tmp_path / "test.sqlite3"
    _seed_db(db_path)

    payload = build_history_payload(db_path, "8h")

    assert payload["range"] == "8h"
    assert len(payload["charge_history"]) == 6
    assert len(payload["system_utilization"]) == 6
    assert len(payload["capacity_history"]) == 6
    assert payload["charging_habits"]["status"] == "ready"
    assert len(payload["daily_sessions"]) >= 1


def test_enrich_advisor_payload_classifies_apps_and_startups():
    raw = {
        "application_analysis": {
            "top_applications": [
                {"name": "MsMpEng.exe", "impact_level": "high", "is_background": True},
                {"name": "chrome.exe", "impact_level": "high", "is_background": False},
            ]
        },
        "startup_analysis": {
            "entries": [
                {"name": "Windows Defender", "source": "HKLM_Run", "enabled": True},
                {"name": "Discord", "source": "HKCU_Run", "enabled": True},
            ]
        },
    }
    enriched = enrich_advisor_payload(raw)
    apps = enriched["application_analysis"]["top_applications"]
    assert apps[0]["is_protected"] is True
    assert apps[1]["is_protected"] is False
    assert enriched["startup_analysis"]["protected_count"] == 1
    assert enriched["startup_analysis"]["review_candidates_count"] == 1


def test_api_server_health_and_history_endpoints(tmp_path):
    db_path = tmp_path / "api.sqlite3"
    _seed_db(db_path)
    bridge = BatterySenseBridge(
        settings=Settings(database_path=db_path),
        database_path=db_path,
        model_dir=tmp_path / "models",
        persist_scans=False,
    )
    server = create_server(bridge, host="127.0.0.1", port=0)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with urlopen(f"http://127.0.0.1:{port}/api/health", timeout=5) as resp:
            health = json.loads(resp.read().decode("utf-8"))
        assert health["status"] == "ok"
        assert health["local_only"] is True
        assert health["database_available"] is True

        with urlopen(f"http://127.0.0.1:{port}/api/dashboard/latest?range=24h", timeout=5) as resp:
            latest = json.loads(resp.read().decode("utf-8"))
        assert latest["latest_scan"] is None
        assert len(latest["history"]["charge_history"]) == 6

        req = Request(f"http://127.0.0.1:{port}/api/scan?range=24h", method="POST")
        with urlopen(req, timeout=15) as resp:
            scanned = json.loads(resp.read().decode("utf-8"))
        assert scanned["latest_scan"]["metadata"]["local_only"] is True
        assert "recommendations" in scanned["latest_scan"]

        # Settings persistence
        s_req = Request(
            f"http://127.0.0.1:{port}/api/settings",
            data=json.dumps({"sampling_interval_seconds": 60, "discharge_endpoint_percent": 15}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(s_req, timeout=5) as resp:
            saved = json.loads(resp.read().decode("utf-8"))
        assert saved["settings"]["sampling_interval_seconds"] == 60
        assert saved["settings"]["discharge_endpoint_percent"] == 15.0

        # Alert store sync, deduplication, acknowledge vs resolved
        synced = bridge.alerts_store.sync_alerts([{"id": "a1", "severity": "warning", "category": "test", "title": "T1", "message": "M1"}])
        assert synced["active_count"] == 1
        uid = synced["active_alerts"][0]["uid"]
        # Re-sync same alert: must NOT duplicate
        synced2 = bridge.alerts_store.sync_alerts([{"id": "a1", "severity": "warning", "category": "test", "title": "T1", "message": "M1"}])
        assert len(synced2["active_alerts"]) == 1
        # Acknowledge
        ack_req = Request(
            f"http://127.0.0.1:{port}/api/alerts/acknowledge",
            data=json.dumps({"uids": [uid]}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(ack_req, timeout=5) as resp:
            acked = json.loads(resp.read().decode("utf-8"))
        assert acked["acknowledged_count"] == 1
        assert acked["active_alerts"][0]["state"] == "acknowledged"
        # Disappear -> genuinely resolved
        resolved = bridge.alerts_store.sync_alerts([])
        assert resolved["resolved_count"] == 1

        # PDF report generation & download
        r_req = Request(
            f"http://127.0.0.1:{port}/api/reports/generate",
            data=json.dumps({"sections": ["health", "runtime", "apps"]}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(r_req, timeout=20) as resp:
            rep = json.loads(resp.read().decode("utf-8"))
        fname = rep["report"]["filename"]
        assert fname.endswith(".pdf")
        with urlopen(f"http://127.0.0.1:{port}/api/reports/download/{fname}", timeout=10) as resp:
            pdf_bytes = resp.read()
        assert pdf_bytes.startswith(b"%PDF")

        # CSV export must contain paired battery + system columns
        with urlopen(f"http://127.0.0.1:{port}/api/export/csv", timeout=5) as resp:
            csv_text = resp.read().decode("utf-8")
        assert "recorded_at" in csv_text
        assert "percent" in csv_text
        assert "cpu_percent" in csv_text
        assert "memory_percent" in csv_text
        assert "power_mode" in csv_text
    finally:
        bridge.close()
        server.shutdown()
        server.server_close()


def test_notification_filtering_and_aligned_defaults(tmp_path):
    store = UISettingsStore(tmp_path)
    defaults = store.load()
    assert defaults["discharge_endpoint_percent"] == 5.0
    assert defaults["retention_days"] == 90

    alerts = [
        {"id": "low_battery", "category": "battery_level", "severity": "warning"},
        {"id": "abnormal_drain", "category": "drain_anomaly", "severity": "warning"},
        {"id": "battery_health_fair", "category": "battery_health", "severity": "info"},
        {"id": "bg_app", "category": "background_activity", "severity": "warning"},
    ]
    filtered = filter_alerts_by_preferences(
        alerts,
        {
            "notify_low_battery": False,
            "notify_high_discharge": True,
            "notify_health_change": False,
        },
    )
    ids = [a["id"] for a in filtered]
    assert "low_battery" not in ids
    assert "battery_health_fair" not in ids
    assert "abnormal_drain" in ids
    assert "bg_app" in ids


def test_background_monitoring_resumes_on_bridge_restart(tmp_path):
    db_path = tmp_path / "resume.sqlite3"
    state_dir = tmp_path / "state"
    UISettingsStore(state_dir).save({"background_monitoring": True, "sampling_interval_seconds": 30})
    bridge = BatterySenseBridge(
        settings=Settings(database_path=db_path),
        database_path=db_path,
        model_dir=tmp_path / "models",
        state_dir=state_dir,
        persist_scans=True,
    )
    try:
        assert bridge.health()["background_monitoring_active"] is True
    finally:
        bridge.close()
    assert bridge.health()["background_monitoring_active"] is False


def test_pdf_report_embeds_real_charts_when_history_exists(tmp_path):
    db_path = tmp_path / "charts.sqlite3"
    _seed_db(db_path)
    bridge = BatterySenseBridge(
        settings=Settings(database_path=db_path),
        database_path=db_path,
        model_dir=tmp_path / "models",
        persist_scans=False,
    )
    try:
        entry = bridge.report_manager.generate_pdf(
            latest_scan={
                "snapshot_summary": {"battery_percent": 80.0, "plugged": False},
                "battery_health": {
                    "current_health": {
                        "health_percent": 90.0,
                        "source": "measured",
                        "design_capacity_mwh": 50000,
                        "full_charge_capacity_mwh": 45000,
                    }
                },
                "runtime_prediction": {"formatted": "3h 30m", "source": "estimated", "confidence": "low"},
            },
            database_path=db_path,
            start_date=None,
            end_date=None,
            sections=["health", "runtime"],
        )
        assert entry["charts_included"] == 3
        pdf_path = bridge.report_manager.resolve_pdf(entry["filename"])
        assert pdf_path is not None
        assert pdf_path.read_bytes().startswith(b"%PDF")
    finally:
        bridge.close()


def test_desktop_auth_token_blocks_unauthorized_api_requests(tmp_path):
    from urllib.error import HTTPError

    db_path = tmp_path / "auth.sqlite3"
    bridge = BatterySenseBridge(
        settings=Settings(database_path=db_path),
        database_path=db_path,
        model_dir=tmp_path / "models",
        persist_scans=False,
    )
    server = create_server(bridge, host="127.0.0.1", port=0, auth_token="secret-desktop-token")
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        # /api/health stays accessible for readiness checks.
        with urlopen(f"http://127.0.0.1:{port}/api/health", timeout=5) as resp:
            assert resp.status == 200

        # Missing token must return 401.
        try:
            urlopen(f"http://127.0.0.1:{port}/api/settings", timeout=5)
            raise AssertionError("Expected 401 Unauthorized without token")
        except HTTPError as err:
            assert err.code == 401

        # Matching header token succeeds.
        req = Request(
            f"http://127.0.0.1:{port}/api/settings",
            headers={"X-BatterySense-Token": "secret-desktop-token"},
        )
        with urlopen(req, timeout=5) as resp:
            assert resp.status == 200

        # Matching query token succeeds (for direct PDF/CSV downloads).
        with urlopen(f"http://127.0.0.1:{port}/api/export/csv?token=secret-desktop-token", timeout=5) as resp:
            assert resp.status == 200
    finally:
        bridge.close()
        server.shutdown()
        server.server_close()
