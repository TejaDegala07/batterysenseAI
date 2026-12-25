# BatterySense AI — Phase 4 Recommendations, Alerts & What-If Analysis

Phase 4 adds a read-only, evidence-grounded optimization layer on top of Phases 1–3. It never terminates processes, disables startup programs, or modifies Windows settings automatically.

## Modules (`src/batterysense/recommendations/`)

| Module | Responsibility |
|---|---|
| `safety.py` | Allowlist protecting essential Windows OS (`System`, `svchost.exe`, `dwm.exe`, etc.), security/antivirus (`MsMpEng.exe`, Windows Defender, etc.), and hardware driver processes/startup entries from ever being flagged as unnecessary. |
| `engine.py` | Hybrid personalized recommendation engine combining telemetry, Phase 3 ML outputs, historical app frequency, discharge correlations, and SHAP drain factors. Covers resource-intensive apps, background apps, startup apps, screen brightness, Windows power modes, charging habits, degradation protection, and thermal load. |
| `alerts.py` | De-noised smart alerts covering abnormal drain, low/critical battery, prolonged high charge on AC, elevated thermal zone, battery wear, and high non-essential background CPU. |
| `whatif.py` | Interactive what-if simulator perturbing brightness, power mode, CPU load, and background process count. Uses real trained ML inference (`ml_model_simulation`) when available, otherwise falls back transparently to a conservative heuristic (`heuristic_estimate`). |
| `service.py` | `BatterySenseAdvisorService` returning a unified, one-click, React-ready JSON payload combining Phases 3 and 4. |
| `cli.py` | Terminal command `batterysense-advise` (supports `--json`, `--db`, `--endpoint-percent`, `--config`, `--models-dir`, `--no-auto-retrain`). |

## Running Phase 4

```powershell
# Reinstall editable package if console scripts were added
python -m pip install -e ".[dev]"

# One-click recommendations, smart alerts, and what-if analysis
batterysense-advise

# React-ready JSON output
batterysense-advise --json
```

All recommendations carry `requires_user_approval: true`, `auto_applied: false`, `confidence`, `estimated_battery_impact`, and supporting `evidence` so users and the future React UI always see *why* a suggestion is made.
