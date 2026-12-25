"""Battery health calculation, historical capacity analysis, and guarded degradation forecasting."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, mean_squared_error

from batterysense.ml.artifacts import save_artifact
from batterysense.ml.schemas import MIN_HEALTH_OBSERVATIONS, MIN_HEALTH_SPAN_DAYS, json_safe
from batterysense.ml.splits import split_chronologically

HEALTH_ARTIFACT_NAME = "degradation_model"


def compute_current_health(
    *,
    design_capacity_mwh: int | float | None,
    full_charge_capacity_mwh: int | float | None,
    cycle_count: int | None = None,
) -> dict[str, Any]:
    """Compute measured capacity-ratio battery health without guessing missing hardware fields."""
    if (
        design_capacity_mwh is None
        or full_charge_capacity_mwh is None
        or design_capacity_mwh <= 0
        or full_charge_capacity_mwh <= 0
    ):
        return {
            "status": "unavailable",
            "source": "unavailable",
            "health_percent": None,
            "degradation_percent": None,
            "design_capacity_mwh": design_capacity_mwh,
            "full_charge_capacity_mwh": full_charge_capacity_mwh,
            "cycle_count": cycle_count,
            "condition": "unknown",
            "formula": "100 * full_charge_capacity_mwh / design_capacity_mwh",
            "reason": "Design capacity and/or full-charge capacity is not exposed by this device.",
        }

    health = float(full_charge_capacity_mwh) / float(design_capacity_mwh) * 100.0
    if not np.isfinite(health) or health <= 0 or health > 200:
        return {
            "status": "invalid",
            "source": "unavailable",
            "health_percent": None,
            "degradation_percent": None,
            "design_capacity_mwh": design_capacity_mwh,
            "full_charge_capacity_mwh": full_charge_capacity_mwh,
            "cycle_count": cycle_count,
            "condition": "unknown",
            "reason": "Reported capacity values produced an out-of-range health percentage.",
        }

    degradation = max(0.0, 100.0 - health)
    return {
        "status": "ready",
        "source": "measured",
        "health_percent": round(health, 2),
        "degradation_percent": round(degradation, 2),
        "design_capacity_mwh": int(design_capacity_mwh),
        "full_charge_capacity_mwh": int(full_charge_capacity_mwh),
        "cycle_count": int(cycle_count) if cycle_count is not None else None,
        "condition": _health_condition(health),
        "formula": "100 * full_charge_capacity_mwh / design_capacity_mwh",
        "note": (
            "Battery health measures current full-charge capacity relative to original design "
            "capacity. It is distinct from remaining runtime and long-term lifespan."
        ),
    }


def _health_condition(health_percent: float) -> str:
    if health_percent >= 90.0:
        return "excellent"
    if health_percent >= 80.0:
        return "good"
    if health_percent >= 65.0:
        return "fair"
    return "degraded"


def analyze_battery_health(
    batteries: pd.DataFrame,
    *,
    current_design_capacity_mwh: int | float | None = None,
    current_full_charge_capacity_mwh: int | float | None = None,
    current_cycle_count: int | None = None,
    model_dir: Any = None,
    min_observations: int = MIN_HEALTH_OBSERVATIONS,
    min_span_days: float = MIN_HEALTH_SPAN_DAYS,
    forecast_horizons_days: tuple[int, ...] = (90, 180, 365),
) -> dict[str, Any]:
    """Analyze current measured health, historical capacity trend, and guarded degradation forecast."""
    valid = pd.DataFrame()
    if not batteries.empty and "recorded_at" in batteries.columns:
        working = batteries.copy()
        working["recorded_at"] = pd.to_datetime(working["recorded_at"], errors="coerce", utc=True)
        if "health_percent_calculated" in working.columns:
            working["_health"] = pd.to_numeric(working["health_percent_calculated"], errors="coerce")
        elif "full_charge_capacity_mwh" in working.columns and "design_capacity_mwh" in working.columns:
            design = pd.to_numeric(working["design_capacity_mwh"], errors="coerce")
            full = pd.to_numeric(working["full_charge_capacity_mwh"], errors="coerce")
            working["_health"] = (full / design * 100.0).where((design > 0) & (full > 0))
        else:
            working["_health"] = np.nan
        valid = working.dropna(subset=["recorded_at", "_health"]).sort_values("recorded_at").reset_index(drop=True)

    # Current measured health prefers live arguments, else latest valid historical row.
    if current_design_capacity_mwh is not None and current_full_charge_capacity_mwh is not None:
        current = compute_current_health(
            design_capacity_mwh=current_design_capacity_mwh,
            full_charge_capacity_mwh=current_full_charge_capacity_mwh,
            cycle_count=current_cycle_count,
        )
    elif not valid.empty:
        latest = valid.iloc[-1]
        current = compute_current_health(
            design_capacity_mwh=latest.get("design_capacity_mwh"),
            full_charge_capacity_mwh=latest.get("full_charge_capacity_mwh"),
            cycle_count=int(latest["cycle_count"]) if pd.notna(latest.get("cycle_count")) else None,
        )
    else:
        current = compute_current_health(
            design_capacity_mwh=None,
            full_charge_capacity_mwh=None,
            cycle_count=current_cycle_count,
        )

    obs_count = int(len(valid))
    if obs_count == 0:
        return {
            "current_health": current,
            "history_summary": {
                "observation_count": 0,
                "span_days": 0.0,
                "unique_health_values": 0,
            },
            "degradation_forecast": {
                "status": "insufficient_data",
                "source": "unavailable",
                "reason": "No valid historical battery capacity observations are available.",
                "horizons": {},
                "estimated_months_to_80_percent": None,
                "artifact_saved": False,
            },
        }

    first_time = valid["recorded_at"].iloc[0]
    last_time = valid["recorded_at"].iloc[-1]
    span_days = float((last_time - first_time).total_seconds() / 86400.0)
    unique_health = int(valid["_health"].round(3).nunique())
    first_health = float(valid["_health"].iloc[0])
    last_health = float(valid["_health"].iloc[-1])

    history_summary = {
        "observation_count": obs_count,
        "span_days": round(span_days, 2),
        "unique_health_values": unique_health,
        "first_recorded_at": first_time.isoformat(),
        "last_recorded_at": last_time.isoformat(),
        "first_health_percent": round(first_health, 2),
        "latest_health_percent": round(last_health, 2),
        "observed_change_percent": round(last_health - first_health, 2),
        "min_health_percent": round(float(valid["_health"].min()), 2),
        "max_health_percent": round(float(valid["_health"].max()), 2),
    }

    if obs_count < min_observations or span_days < min_span_days:
        return json_safe(
            {
                "current_health": current,
                "history_summary": history_summary,
                "degradation_forecast": {
                    "status": "insufficient_data",
                    "source": "unavailable",
                    "reason": (
                        f"Degradation forecasting requires at least {min_observations} capacity "
                        f"observations spanning >= {min_span_days:.0f} days; found {obs_count} "
                        f"observations spanning {span_days:.2f} days. No unsupported lifespan "
                        "prediction was generated."
                    ),
                    "min_observations_required": min_observations,
                    "min_span_days_required": min_span_days,
                    "horizons": {},
                    "estimated_months_to_80_percent": None,
                    "artifact_saved": False,
                },
            }
        )

    valid["_days"] = (valid["recorded_at"] - first_time).dt.total_seconds() / 86400.0
    split = split_chronologically(valid, time_col="recorded_at", test_fraction=0.25)

    X_train = split.train[["_days"]].to_numpy(dtype=float)
    y_train = split.train["_health"].to_numpy(dtype=float)
    X_test = split.test[["_days"]].to_numpy(dtype=float)
    y_test = split.test["_health"].to_numpy(dtype=float)

    model = LinearRegression()
    model.fit(X_train, y_train)
    eval_metrics: dict[str, Any] = {}
    if len(y_test) >= 1:
        test_pred = model.predict(X_test)
        base_pred = np.full_like(y_test, fill_value=float(np.median(y_train)))
        eval_metrics = {
            "linear_mae_percent": round(float(mean_absolute_error(y_test, test_pred)), 4),
            "linear_rmse_percent": round(float(np.sqrt(mean_squared_error(y_test, test_pred))), 4),
            "baseline_median_mae_percent": round(float(mean_absolute_error(y_test, base_pred)), 4),
            "train_rows": int(len(split.train)),
            "test_rows": int(len(split.test)),
        }

    # Refit on full valid history for forward projection with residual-based uncertainty.
    X_all = valid[["_days"]].to_numpy(dtype=float)
    y_all = valid["_health"].to_numpy(dtype=float)
    full_model = LinearRegression()
    full_model.fit(X_all, y_all)
    residuals = y_all - full_model.predict(X_all)
    residual_std = float(np.std(residuals, ddof=2)) if len(residuals) > 2 else float(np.std(residuals))
    slope_per_day = float(full_model.coef_[0])
    slope_per_month = slope_per_day * 30.4375
    current_day = float(valid["_days"].iloc[-1])

    horizons: dict[str, dict[str, Any]] = {}
    for days in forecast_horizons_days:
        future_day = current_day + float(days)
        pred_health = float(np.clip(full_model.predict([[future_day]])[0], 0.0, 100.0))
        # Widen uncertainty with forecast distance relative to observed span.
        scale = 1.0 + (float(days) / max(span_days, 1.0)) * 0.25
        margin = max(0.5, 1.96 * residual_std * scale)
        horizons[f"{days}_days"] = {
            "predicted_health_percent": round(pred_health, 2),
            "lower_bound_percent": round(max(0.0, pred_health - margin), 2),
            "upper_bound_percent": round(min(100.0, pred_health + margin), 2),
            "source": "predicted",
        }

    months_to_80: float | None = None
    lifespan_note = "Observed slope is non-negative or negligible; cannot estimate time to 80% health."
    if slope_per_month < -0.01 and last_health > 80.0:
        est_months = (last_health - 80.0) / abs(slope_per_month)
        if np.isfinite(est_months) and 0 < est_months <= 240:
            months_to_80 = round(float(est_months), 1)
            lifespan_note = (
                "Linear extrapolation assuming current degradation rate continues unchanged; "
                "actual lifespan varies with temperature, charging habits, and usage."
            )
    elif last_health <= 80.0:
        months_to_80 = 0.0
        lifespan_note = "Battery health is already at or below 80% of design capacity."

    artifact_path = None
    if model_dir is not None:
        bundle = {
            "model": full_model,
            "origin_timestamp": first_time.isoformat(),
            "residual_std": residual_std,
            "span_days": span_days,
            "slope_per_day": slope_per_day,
        }
        artifact_path, _ = save_artifact(
            model_dir,
            HEALTH_ARTIFACT_NAME,
            bundle,
            {
                "model_type": "degradation_linear_trend",
                "observation_count": obs_count,
                "span_days": round(span_days, 2),
                "slope_percent_per_month": round(slope_per_month, 4),
                "evaluation": eval_metrics,
            },
        )

    return json_safe(
        {
            "current_health": current,
            "history_summary": history_summary,
            "degradation_forecast": {
                "status": "ready",
                "source": "predicted",
                "model_name": "linear_capacity_trend",
                "slope_percent_per_month": round(slope_per_month, 4),
                "residual_std_percent": round(residual_std, 4),
                "evaluation": eval_metrics,
                "horizons": horizons,
                "estimated_months_to_80_percent": months_to_80,
                "lifespan_note": lifespan_note,
                "confidence": "medium" if obs_count >= 30 and span_days >= 30 else "low",
                "artifact_saved": artifact_path is not None,
                "artifact_path": str(artifact_path) if artifact_path else None,
            },
        }
    )
