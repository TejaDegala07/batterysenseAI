# BatterySense AI — Phase 1 and Phase 2 Foundation

A local-first Windows 10/11 foundation for observing laptop battery and system telemetry. Phase 1 includes read-only collectors, a local SQLite history store, configurable background monitoring, and a terminal demo. Phase 2 adds local preprocessing, feature engineering, data quality reporting, candidate CSV exports, and an EDA notebook. No ML models or AI recommendation engine are implemented. The eventual frontend direction is React.js within a Windows desktop application; frontend work is out of scope here.

## Requirements

- Windows 10 or Windows 11 for full Windows-specific metrics.
- Python 3.11 or newer.
- Some optional metrics depend on device firmware, Windows providers, and permissions. Missing measurements are stored as SQL `NULL`; CPU or memory activity is never presented as application power consumption.

## Setup

Create/activate a virtual environment, then install the project and development dependencies:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

The repository's `.venv` is local and ignored by Git. Runtime dependencies include `psutil`, Windows-only WMI support (`WMI`, `pywin32`), pandas, and matplotlib. SQLite, logging, threading, and configuration parsing otherwise use the Python standard library. Development dependencies include pytest and ipykernel.

## Run the terminal monitor

```powershell
batterysense --interval 30
```

Or without installing the console script:

```powershell
python -m batterysense.cli --interval 30
```

Use `Ctrl+C` to stop. The demo prints current telemetry and writes data under `%LOCALAPPDATA%\BatterySense\` (database, logs, and generated default configuration). Monitoring runs without administrator privileges; unavailable fields are shown as `Unavailable`.

## Configuration

On first run, a default TOML file is created at `%LOCALAPPDATA%\BatterySense\config.toml`. Settings include the dynamic sampling interval, slower static refresh interval, database path, retention period, and log level. Paths can be overridden with `--config` or `--db`.

## Data collected

- Battery percentage, AC/charging state, remaining-time estimate from the OS, capacity/health/cycle/rate fields when exposed by WMI.
- CPU and RAM utilization, uptime, device/OS identity, and available thermal-zone, display-brightness, and active power-scheme readings.
- Process PID/name/CPU/RAM and whether the process currently has a visible top-level window (Windows only). These are activity indicators, **not** power measurements.
- Startup entries discovered from standard Run/RunOnce registry keys and user/common Startup folders. Detection is read-only. `enabled` is nullable when Windows' StartupApproved state cannot be confidently matched; scheduled tasks and services are not inventoried.

Hardware coverage varies. GPU utilization is unavailable in this baseline: enumerating the Windows GPU performance-counter WMI provider took over 40 seconds on the development laptop, which conflicts with the lightweight sampling requirement. ACPI thermal zones may not be CPU temperature. Battery design/full capacity, cycle count, and charge/discharge rates are only reported when firmware/WMI exposes them. The program does not change settings, disable startup items, stop processes, or upload data.

## Tests

```powershell
python -m pytest
```

Hardware and Windows API tests use mocks where appropriate. For real-device verification, compare available values with Windows Settings/Task Manager and `powercfg /batteryreport`; discrepancies may result from reporting cadence, firmware, or provider-specific units.

## Phase 2: local preprocessing and EDA

Run the preprocessing and export pipeline:

```powershell
batterysense-preprocess
```

It reads the configured SQLite file read-only and writes cleaned telemetry, the four candidate datasets, and `dataset_quality_report.json` under `%LOCALAPPDATA%\BatterySense\processed\` by default. Override with `--db`, `--output`, or `--config`. Outputs are local and excluded from Git; runtime/degradation candidate files may be empty when verified labels or history do not exist.

Open `phase2_eda.ipynb` in VS Code to inspect source records, quality, and charts. Notebook outputs are not pre-saved to avoid committing personal readings. Public dataset sources, licensing notes, feature definitions, target construction, and limitations are documented in [docs/phase2-datasets.md](docs/phase2-datasets.md).

## Project layout

```text
src/batterysense/
  collectors/       battery, system, process, and Windows inventory collection
  database/         SQLite schema and persistence
  monitoring/       start/pause/resume/stop worker
  preprocessing/    local preprocessing, feature engineering, and export pipeline
  ml/               Phase 3 ML models, anomaly detection, app analysis, SHAP explainability
  recommendations/  Phase 4 personalized recommendations, smart alerts, and what-if analysis
  ui/               reserved for a later phase
  cli.py            terminal demonstration
  preprocessing/cli.py  local CSV export and quality-report command
  ml/cli.py         Phase 3 local training and one-click live analysis commands
  recommendations/cli.py  Phase 4 one-click optimization advisor command
  config.py         local configuration
 tests/
```

## Phase 3: machine learning & one-click analysis

```powershell
batterysense-train
batterysense-analyze
batterysense-analyze --json
```

See [docs/phase3-ml.md](docs/phase3-ml.md) for algorithm details, leakage prevention, data-sufficiency guards, and honest fallback behavior.

## Phase 4: recommendations, alerts & what-if analysis

```powershell
batterysense-advise
batterysense-advise --json
```

See [docs/phase4-recommendations.md](docs/phase4-recommendations.md) for safety allowlists, recommendation categories, smart alerts, and what-if simulation details.

## Phase 5: React desktop dashboard (all 10 pages)

Start the local Python API bridge:

```powershell
batterysense-api
```

In a second terminal, start the React + Vite frontend:

```powershell
cd frontend
npm install
npm run dev
```

Open `http://127.0.0.1:5173`. Implemented pages: **Overview**, **Battery Health**, **Applications**, **Startup Apps**, **Analytics**, **AI Recommendations**, **What-If Analysis**, **Alerts**, **Reports**, and **Settings**.

## Phase 6: Windows desktop app & packaging

Run as a standalone desktop window (PyWebView + Edge WebView2):

```powershell
npm --prefix frontend run build
batterysense-desktop
```

Build the Windows executable (`dist\BatterySenseAI\BatterySenseAI.exe`):

```powershell
.\.venv\Scripts\pyinstaller.exe packaging\batterysense.spec --noconfirm
```

Compile the Windows installer (`dist\installer\BatterySenseAI-Setup.exe`) using Inno Setup 6:

```powershell
"C:\Program Files (x86)\Inno Setup 6\ISCC.exe" packaging\installer.iss
```

See [docs/phase6-packaging.md](docs/phase6-packaging.md) for security controls, SmartScreen notice, and deployment checklist.

All persisted timestamps are UTC ISO-8601 strings. Retention pruning is configurable and runs during monitoring. No data leaves the device.
