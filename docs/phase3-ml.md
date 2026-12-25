# BatterySense AI — Phase 3 Machine Learning & Evaluation

This document describes the Phase 3 ML architecture, algorithms, validation strategy, honest fallback behavior, and current real-data readiness.

## Modules (`src/batterysense/ml/`)

| Module | Responsibility |
|---|---|
| `schemas.py` | Data-sufficiency thresholds, permitted feature lists, hours/minutes formatting, JSON-safe serialization. |
| `splits.py` | Leakage-free chronological session splitting and device-grouped splitting (never randomly splits adjacent samples from the same session). |
| `artifacts.py` | Local Joblib model persistence paired with JSON metadata manifests under `%LOCALAPPDATA%\BatterySense\models\`. |
| `runtime.py` | Remaining battery runtime regression comparing `LinearRegression`, `RandomForestRegressor`, and `XGBRegressor` against median and optional physics-rate baselines. Evaluates MAE, RMSE, R², and per-row inference latency. |
| `health.py` | Measured capacity-ratio health (`100 * full_charge_capacity_mwh / design_capacity_mwh`), historical capacity change summary, and guarded linear degradation forecasting with uncertainty intervals. |
| `anomaly.py` | `IsolationForest` abnormal battery drain detection on discharging telemetry with workload/power-mode context adjustment and optional labeled evaluation (precision, recall, F1, confusion matrix). |
| `applications.py` | Read-only process activity ranking (grouped by application name), background classification, optional CPU-vs-discharge Pearson correlation, and startup inventory summary. Never presents CPU/RAM as measured power wattage. |
| `explainability.py` | SHAP explanations (`TreeExplainer` for Random Forest / XGBoost, `LinearExplainer` for Linear Regression) with graceful fallback to model-native coefficients/importances. Produces structured JSON for Phase 4. |
| `service.py` | `BatterySenseMLService` coordinating training, evaluation report generation (`model_evaluation_report.json`), artifact loading, and one-click React-ready JSON analysis of live `MonitorSnapshot` objects. |
| `cli.py` | Terminal entry points: `batterysense-train` and `batterysense-analyze` (supports `--json`). |

## Data-Sufficiency Guards & Honest Fallbacks

No synthetic data or fabricated metrics are used. Each model checks sufficiency before training:

| Capability | Minimum Requirement | Behavior When Insufficient |
|---|---|---|
| Runtime prediction (observed) | `>= 20` labeled rows across `>= 2` complete discharge sessions reaching `<= endpoint_percent` (default `5%`) | If qualifying partial sessions exist (`>= 60 s`, `>= 5%` SOC drop), trains a **provisional** model labeled `source: "estimated"`, `prediction_origin: "provisional_ml_model"`. Otherwise uses tiered fallback: discharge-rate estimate → hardware wattage estimate (`rate_mw` + capacity) → Windows OS `seconds_left` estimate. |
| Degradation forecasting | `>= 10` valid capacity observations spanning `>= 7` days | Reports measured current health (`source: "measured"`) and sets forecast to `status: "insufficient_data"` with no unsupported lifespan estimate. |
| Abnormal drain detection | `>= 20` discharging rows with `discharge_rate_percent_per_hour` or `rate_mw` | Returns `status: "insufficient_data"`; suppresses alerts whenever device is plugged in / charging. |
| App discharge correlation | `>= 10` paired discharging samples with process CPU history | Ranks current activity score only; correlation section returns `status: "insufficient_data"`. |

## Configurable Discharge Endpoints & Automatic Retraining

Configure in `%LOCALAPPDATA%\BatterySense\config.toml` (or pass `--endpoint-percent` on the CLI):

```toml
[ml]
discharge_endpoint_percent = 5.0       # Target low-charge SOC (%) between 0 and 50
min_partial_soc_drop_percent = 5.0     # Minimum drop (%) for partial-session estimates
auto_retrain = true                    # Auto-train/upgrade inside one-click analyze
min_new_rows_for_retrain = 10          # Retrain threshold for new genuine rows
```

- **Strict separation:** Observed targets (`remaining_discharge_seconds_observed`, `source: "predicted"`) and partial-session estimates (`remaining_discharge_seconds_partial_est`, `source: "estimated"`, `is_provisional: true`) are stored in separate columns and never silently merged.
- **No silent downgrades:** A provisional partial-session model will never overwrite an existing observed-target model.
- **One-click auto-improvement:** `batterysense-analyze` checks `training_state.json` and automatically retrains personalized models when enough new genuine telemetry arrives (disable with `--no-auto-retrain`).

## Collecting Genuine Training Data on Your Laptop

1. **Start background telemetry collection** (unplugged during normal use, 30-second interval):
   ```powershell
   batterysense --interval 30
   ```
   Collect **2+ discharge sessions** (ideally 6–10 across light, medium, and heavy workloads). Even partial sessions that drop by `>= 5%` SOC now unlock provisional ML estimates; reaching your configured `--endpoint-percent` (e.g. `5%`, `10%`, or `15%`) upgrades the model to observed ground truth.
2. **Audit data readiness** (optional):
   ```powershell
   batterysense-preprocess
   batterysense-preprocess --endpoint-percent 10
   ```
3. **One-click analysis (auto-trains when ready):**
   ```powershell
   batterysense-analyze
   batterysense-analyze --endpoint-percent 10
   ```
   Manual `batterysense-train` remains available whenever you want to inspect the full comparison summary on demand.

## Model Selection & Leakage Prevention

- **Runtime target:** `remaining_discharge_seconds_observed` only (never OS `seconds_left` or incomplete session durations).
- **Splitting:** Complete sessions are held out chronologically (`split_sessions_chronologically`). If multiple devices exist, whole devices are held out first.
- **Selection rule:** Non-baseline models are ranked by holdout MAE, RMSE, and single-row inference latency. If the best ML model performs more than 5% worse than the median baseline on MAE, the baseline is selected instead.
- **Degradation:** Chronological row holdout evaluates linear trend MAE/RMSE against a median baseline before refitting on full history for forward 90/180/365-day projections with residual-based uncertainty bands. Time-to-80%-health is only estimated when the observed slope is meaningfully negative (`< -0.01%` per month).

## Running Phase 3 Commands

```powershell
# Reinstall editable package if scripts were added
python -m pip install -e ".[dev]"

# Train and evaluate eligible models from local SQLite DB
batterysense-train

# Run one-click live analysis (human-readable)
batterysense-analyze

# Run one-click live analysis (React-ready JSON)
batterysense-analyze --json
```

## Current Real-Device Readiness

At the last inspected local database state (Phase 2), the database contained 1 legacy battery reading, 1 system reading (0 paired samples), 1 process snapshot, and 1 startup inventory refresh. Therefore:

- **Runtime prediction model:** not yet trained (0 eligible discharge sessions). Live analysis honestly falls back to OS/rate estimate when discharging.
- **Degradation forecast model:** not yet trained (1 capacity observation). Live analysis reports measured current health when firmware exposes capacity fields.
- **Abnormal drain model:** not yet trained (0 paired discharging rows with discharge rate).
- **Application & startup analysis:** works immediately on live snapshots using read-only activity metrics.

Phase 4 (recommendation engine) and React frontend work have **not** started.
