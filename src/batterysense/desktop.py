"""Standalone Windows desktop launcher wrapping the local API bridge and React UI in PyWebView."""

from __future__ import annotations

import logging
import os
import secrets
import sys
import threading
import time
from pathlib import Path
from urllib.request import urlopen

from batterysense.api.server import BatterySenseBridge, create_server
from batterysense.config import Settings, user_data_dir
from batterysense.logging_config import configure_logging
from batterysense.ml.schemas import default_model_dir

logger = logging.getLogger(__name__)


def _resolve_static_dir() -> Path:
    """Locate bundled React frontend/dist in both dev and PyInstaller frozen modes."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        candidate = Path(sys._MEIPASS) / "frontend" / "dist"  # type: ignore[attr-defined]
        if candidate.exists():
            return candidate
    return Path(__file__).resolve().parents[2] / "frontend" / "dist"


def _acquire_single_instance_lock() -> object | None:
    """Prevent duplicate BatterySense AI desktop instances on Windows using a named mutex."""
    if os.name != "nt":
        return True
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        mutex = kernel32.CreateMutexW(None, False, "Local\\BatterySenseAI_Desktop_Singleton")
        if not mutex:
            return None
        # ERROR_ALREADY_EXISTS == 183
        if kernel32.GetLastError() == 183:
            kernel32.CloseHandle(mutex)
            return None
        return mutex
    except Exception:
        return True


def _wait_for_backend(port: int, timeout_seconds: float = 10.0) -> bool:
    deadline = time.monotonic() + timeout_seconds
    url = f"http://127.0.0.1:{port}/api/health"
    while time.monotonic() < deadline:
        try:
            with urlopen(url, timeout=1.0) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            time.sleep(0.15)
    return False


def main() -> None:
    lock = _acquire_single_instance_lock()
    if lock is None:
        logger.warning("BatterySense AI is already running.")
        return

    settings = Settings.load()
    configure_logging(settings.log_level, user_data_dir() / "logs")
    static_dir = _resolve_static_dir()
    if not static_dir.exists():
        raise RuntimeError(
            f"Built React frontend not found at {static_dir}. Run 'npm --prefix frontend run build' first."
        )

    token = secrets.token_urlsafe(24)
    bridge = BatterySenseBridge(
        settings=settings,
        database_path=settings.database_path,
        model_dir=default_model_dir(),
        persist_scans=True,
    )
    # Bind port=0 to avoid conflicts with any port already in use on localhost.
    server = create_server(
        bridge,
        host="127.0.0.1",
        port=0,
        static_dir=static_dir,
        auth_token=token,
    )
    port = server.server_address[1]
    api_thread = threading.Thread(target=server.serve_forever, name="BatterySenseAPI", daemon=True)
    api_thread.start()

    if not _wait_for_backend(port):
        bridge.close()
        server.shutdown()
        server.server_close()
        raise RuntimeError("Local BatterySense AI backend failed to become ready.")

    app_url = f"http://127.0.0.1:{port}/?token={token}"
    try:
        import webview

        window = webview.create_window(
            title="BatterySense AI",
            url=app_url,
            width=1320,
            height=840,
            min_size=(1024, 680),
            background_color="#f4f7f7",
        )
        webview.start()
        del window
    finally:
        # Stop background monitoring worker only if user did not explicitly enable it.
        keep_bg = bool(bridge.settings_store.load().get("background_monitoring", False))
        if not keep_bg:
            bridge.close()
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
