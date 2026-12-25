"""Battery runtime prediction: baseline comparison, ML training, evaluation, and honest fallback."""

from __future__ import annotations

import time
from typing import Any

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyRegressor
from sklearn.ensemble import RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from xgboost import XGBRegressor

from batterysense.ml.artifacts import load_artifact, save_artifact
from batterysense.ml.schemas import (
    DEFAULT_ENDPOINT_PERCENT,
    MIN_RUNTIME_ROWS,
    MIN_RUNTIME_SESSIONS,
    RUNTIME_CATEGORICAL_FEATURES,
    RUNTIME_NUMERIC_FEATURES,
    RUNTIME_PARTIAL_TARGET_COLUMN,
    RUNTIME_TARGET_COLUMN,
    format_duration_hours_minutes,
    json_safe,
)
from batterysense.ml.splits import split_sessions_chronologically

RUNTIME_ARTIFACT_NAME = "runtime_model"


def _build_preprocessor(
    numeric_cols: list[str],
    categorical_cols: list[str],
    *,
    scale_numeric: bool = False,
) -> ColumnTransformer:
    transformers: list[tuple[str, Any, list[str]]] = []
    if numeric_cols:
        steps: list[tuple[str, Any]] = [("imputer", SimpleImputer(strategy="median"))]
        if scale_numeric:
            steps.append(("scaler", StandardScaler()))
        transformers.append(("num", Pipeline(steps), numeric_cols))
    if categorical_cols:
        cat_pipe = Pipeline(
            [
                ("imputer", SimpleImputer(strategy="most_frequent")),
                ("encoder", OneHotEncoder(handle_unknown="ignore", sparse_output=False)),
            ]
        )
        transformers.append(("cat", cat_pipe, categorical_cols))
    return ColumnTransformer(transformers=transformers, remainder="drop")


def _select_available_features(frame: pd.DataFrame) -> tuple[list[str], list[str]]:
    numeric = [
        col for col in RUNTIME_NUMERIC_FEATURES
        if col in frame.columns and pd.to_numeric(frame[col], errors="coerce").notna().any()
    ]
    categorical = [
        col for col in RUNTIME_CATEGORICAL_FEATURES
        if col in frame.columns and frame[col].notna().any()
    ]
    return numeric, categorical


def _prepare_feature_frame(
    frame: pd.DataFrame,
    numeric_cols: list[str],
    categorical_cols: list[str],
) -> pd.DataFrame:
    out = pd.DataFrame(index=frame.index)
    for col in numeric_cols:
        out[col] = pd.to_numeric(frame[col], errors="coerce") if col in frame.columns else np.nan
    for col in categorical_cols:
        if col in frame.columns:
            out[col] = frame[col].astype("object").where(frame[col].notna(), np.nan)
        else:
            out[col] = np.nan
    return out


def _evaluate_predictions(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, float | None]:
    mae_sec = float(mean_absolute_error(y_true, y_pred))
    rmse_sec = float(np.sqrt(mean_squared_error(y_true, y_pred)))
    r2: float | None = None
    if len(y_true) >= 2 and float(np.std(y_true)) > 0:
        r2 = float(r2_score(y_true, y_pred))
    return {
        "mae_seconds": round(mae_sec, 3),
        "mae_minutes": round(mae_sec / 60.0, 3),
        "rmse_seconds": round(rmse_sec, 3),
        "rmse_minutes": round(rmse_sec / 60.0, 3),
        "r2": round(r2, 4) if r2 is not None else None,
    }


def _candidate_estimators(random_state: int) -> dict[str, tuple[Any, bool, dict[str, Any]]]:
    return {
        "baseline_median": (
            DummyRegressor(strategy="median"),
            False,
            {"strategy": "median"},
        ),
        "linear_regression": (
            LinearRegression(),
            True,
            {"fit_intercept": True},
        ),
        "random_forest": (
            RandomForestRegressor(
                n_estimators=100,
                max_depth=10,
                min_samples_leaf=2,
                random_state=random_state,
                n_jobs=1,
            ),
            False,
            {"n_estimators": 100, "max_depth": 10, "min_samples_leaf": 2, "random_state": random_state},
        ),
        "xgboost": (
            XGBRegressor(
                n_estimators=100,
                max_depth=4,
                learning_rate=0.08,
                subsample=0.8,
                colsample_bytree=0.8,
                random_state=random_state,
                n_jobs=1,
                verbosity=0,
            ),
            False,
            {
                "n_estimators": 100,
                "max_depth": 4,
                "learning_rate": 0.08,
                "subsample": 0.8,
                "colsample_bytree": 0.8,
                "random_state": random_state,
            },
        ),
    }


def _select_best_model(results: dict[str, dict[str, Any]]) -> str | None:
    """Pick the best non-baseline model balancing MAE, RMSE, reliability, and latency."""
    candidates = [
        name for name, info in results.items()
        if name != "baseline_median" and info.get("status") == "evaluated"
    ]
    if not candidates:
        return "baseline_median" if "baseline_median" in results else None

    def rank_key(name: str) -> tuple[float, float, float]:
        metrics = results[name]["metrics"]
        mae = metrics["mae_seconds"]
        rmse = metrics["rmse_seconds"]
        latency = results[name].get("inference_ms_per_row", 0.0)
        return (mae, rmse, latency)

    best = min(candidates, key=rank_key)
    baseline = results.get("baseline_median")
    if baseline and baseline.get("status") == "evaluated":
        best_mae = results[best]["metrics"]["mae_seconds"]
        base_mae = baseline["metrics"]["mae_seconds"]
        if best_mae > base_mae * 1.05:
            # Do not promote a complex model that performs noticeably worse than the median baseline.
            return "baseline_median"
    return best


def train_runtime_models(
    merged: pd.DataFrame,
    *,
    model_dir: Any = None,
    min_rows: int = MIN_RUNTIME_ROWS,
    min_sessions: int = MIN_RUNTIME_SESSIONS,
    test_fraction: float = 0.25,
    random_state: int = 42,
    device_col: str | None = None,
    endpoint_percent: float = DEFAULT_ENDPOINT_PERCENT,
    allow_partial_targets: bool = True,
) -> dict[str, Any]:
    """Train, compare, evaluate, and optionally persist battery runtime regression models.

    Prefers complete observed discharge sessions ('remaining_discharge_seconds_observed').
    When insufficient observed sessions exist and ``allow_partial_targets=True``, can train
    a clearly labeled provisional model on partial-session estimates without ever overwriting
    an existing observed-target model.
    """
    if merged.empty:
        return {
            "status": "insufficient_data",
            "reason": (
                "No paired discharging telemetry with observed runtime targets "
                f"('{RUNTIME_TARGET_COLUMN}') is available yet."
            ),
            "target_column": RUNTIME_TARGET_COLUMN,
            "target_type": "none",
            "is_provisional": False,
            "endpoint_percent": float(endpoint_percent),
            "labeled_rows": 0,
            "complete_sessions": 0,
            "min_rows_required": min_rows,
            "min_sessions_required": min_sessions,
            "selected_model": None,
            "models": {},
            "artifact_saved": False,
        }

    # Check observed targets first; fall back to partial-session estimates only if enabled.
    target_column = RUNTIME_TARGET_COLUMN
    target_type = "observed"
    is_provisional = False

    def _usable_rows(col: str) -> tuple[pd.DataFrame, int]:
        if col not in merged.columns:
            return merged.iloc[0:0].copy(), 0
        frame = merged.copy()
        frame[col] = pd.to_numeric(frame[col], errors="coerce")
        frame = frame.dropna(subset=[col]).reset_index(drop=True)
        sess = int(frame["session_id"].dropna().nunique()) if "session_id" in frame.columns else 0
        return frame, sess

    labeled, session_count = _usable_rows(RUNTIME_TARGET_COLUMN)
    if (len(labeled) < min_rows or session_count < min_sessions) and allow_partial_targets:
        part_labeled, part_sessions = _usable_rows(RUNTIME_PARTIAL_TARGET_COLUMN)
        if len(part_labeled) >= min_rows and part_sessions >= min_sessions:
            labeled = part_labeled
            session_count = part_sessions
            target_column = RUNTIME_PARTIAL_TARGET_COLUMN
            target_type = "partial_session_estimate"
            is_provisional = True

    if len(labeled) < min_rows or session_count < min_sessions:
        return {
            "status": "insufficient_data",
            "reason": (
                f"Runtime training requires at least {min_rows} labeled rows across "
                f"{min_sessions} discharge sessions (reaching <= {endpoint_percent:g}% SOC "
                "or qualifying partial discharge drops); "
                f"found {len(labeled)} rows across {session_count} sessions."
            ),
            "target_column": target_column,
            "target_type": "none",
            "is_provisional": False,
            "endpoint_percent": float(endpoint_percent),
            "labeled_rows": int(len(labeled)),
            "complete_sessions": session_count,
            "min_rows_required": min_rows,
            "min_sessions_required": min_sessions,
            "selected_model": None,
            "models": {},
            "artifact_saved": False,
        }

    # Never downgrade an existing observed-target model to a partial-session provisional model.
    if is_provisional and model_dir is not None:
        existing_bundle, _ = load_artifact(model_dir, RUNTIME_ARTIFACT_NAME)
        if existing_bundle is not None and not existing_bundle.get("is_provisional", False):
            return {
                "status": "kept_existing_observed_model",
                "reason": (
                    "Existing model was trained on complete observed discharge sessions; "
                    "not overwriting it with partial-session estimates."
                ),
                "target_column": existing_bundle.get("target_column", RUNTIME_TARGET_COLUMN),
                "target_type": "observed",
                "is_provisional": False,
                "endpoint_percent": float(endpoint_percent),
                "selected_model": existing_bundle.get("model_name"),
                "artifact_saved": False,
            }

    numeric_cols, categorical_cols = _select_available_features(labeled)
    if not numeric_cols and not categorical_cols:
        return {
            "status": "insufficient_data",
            "reason": "Labeled runtime rows exist, but no non-null predictor features are available.",
            "target_column": target_column,
            "target_type": target_type,
            "is_provisional": is_provisional,
            "endpoint_percent": float(endpoint_percent),
            "labeled_rows": int(len(labeled)),
            "complete_sessions": session_count,
            "selected_model": None,
            "models": {},
            "artifact_saved": False,
        }

    split = split_sessions_chronologically(
        labeled,
        session_col="session_id",
        time_col="recorded_at_battery",
        device_col=device_col,
        test_fraction=test_fraction,
    )
    if split.train.empty or split.test.empty:
        return {
            "status": "insufficient_data",
            "reason": (
                "Unable to create a leakage-free train/test split "
                f"(strategy='{split.strategy}', train_rows={len(split.train)}, test_rows={len(split.test)})."
            ),
            "target_column": target_column,
            "target_type": target_type,
            "is_provisional": is_provisional,
            "endpoint_percent": float(endpoint_percent),
            "labeled_rows": int(len(labeled)),
            "complete_sessions": session_count,
            "selected_model": None,
            "models": {},
            "artifact_saved": False,
        }

    X_train = _prepare_feature_frame(split.train, numeric_cols, categorical_cols)
    y_train = split.train[target_column].to_numpy(dtype=float)
    X_test = _prepare_feature_frame(split.test, numeric_cols, categorical_cols)
    y_test = split.test[target_column].to_numpy(dtype=float)

    fitted_pipelines: dict[str, Pipeline] = {}
    results: dict[str, dict[str, Any]] = {}
    for name, (estimator, scale_numeric, params) in _candidate_estimators(random_state).items():
        preprocessor = _build_preprocessor(numeric_cols, categorical_cols, scale_numeric=scale_numeric)
        pipeline = Pipeline([("preprocess", preprocessor), ("model", estimator)])
        t0 = time.perf_counter()
        pipeline.fit(X_train, y_train)
        fit_ms = (time.perf_counter() - t0) * 1000.0

        t1 = time.perf_counter()
        preds = np.clip(pipeline.predict(X_test), 0.0, None)
        pred_ms = ((time.perf_counter() - t1) * 1000.0) / max(len(X_test), 1)

        metrics = _evaluate_predictions(y_test, preds)
        fitted_pipelines[name] = pipeline
        results[name] = {
            "status": "evaluated",
            "parameters": params,
            "metrics": metrics,
            "fit_ms": round(fit_ms, 3),
            "inference_ms_per_row": round(pred_ms, 4),
        }

    # Optional simple physics baseline when discharge rate & SOC are observed.
    if "percent" in split.test.columns and "discharge_rate_percent_per_hour" in split.test.columns:
        pct = pd.to_numeric(split.test["percent"], errors="coerce")
        rate = pd.to_numeric(split.test["discharge_rate_percent_per_hour"], errors="coerce")
        valid = pct.notna() & rate.notna() & rate.gt(0)
        if valid.sum() >= 1:
            phys_pred = ((pct[valid] - endpoint_percent).clip(lower=0.0) / rate[valid]) * 3600.0
            results["physics_rate_baseline"] = {
                "status": "evaluated_subset",
                "subset_rows": int(valid.sum()),
                "metrics": _evaluate_predictions(y_test[valid.to_numpy()], phys_pred.to_numpy(dtype=float)),
                "note": (
                    f"Deterministic (SOC - {endpoint_percent:g}%) / observed_discharge_rate "
                    "estimate on rows with valid rate."
                ),
            }

    selected = _select_best_model(results)
    selected_pipeline = fitted_pipelines[selected] if selected else None
    artifact_path = None
    metadata_path = None

    metadata = {
        "model_type": "runtime_regression",
        "selected_model": selected,
        "target_column": target_column,
        "target_type": target_type,
        "is_provisional": is_provisional,
        "endpoint_percent": float(endpoint_percent),
        "numeric_features": numeric_cols,
        "categorical_features": categorical_cols,
        "split_strategy": split.strategy,
        "train_rows": int(len(split.train)),
        "test_rows": int(len(split.test)),
        "train_groups": split.train_groups,
        "test_groups": split.test_groups,
        "models": results,
    }

    if model_dir is not None and selected_pipeline is not None:
        # Store a small background sample (up to 50 rows) for SHAP explanations.
        background = X_train.iloc[:50].copy()
        bundle = {
            "pipeline": selected_pipeline,
            "model_name": selected,
            "target_column": target_column,
            "target_type": target_type,
            "is_provisional": is_provisional,
            "endpoint_percent": float(endpoint_percent),
            "numeric_features": numeric_cols,
            "categorical_features": categorical_cols,
            "background": background,
            "train_mae_seconds": results[selected]["metrics"]["mae_seconds"],
            "test_mae_seconds": results[selected]["metrics"]["mae_seconds"],
            "test_rmse_seconds": results[selected]["metrics"]["rmse_seconds"],
            "test_r2": results[selected]["metrics"]["r2"],
        }
        artifact_path, metadata_path = save_artifact(model_dir, RUNTIME_ARTIFACT_NAME, bundle, metadata)

    return json_safe(
        {
            "status": "trained",
            "reason": (
                f"Selected '{selected}' using {split.strategy} validation "
                f"on {target_type} targets (endpoint <= {endpoint_percent:g}% SOC)."
            ),
            "selected_model": selected,
            "target_column": target_column,
            "target_type": target_type,
            "is_provisional": is_provisional,
            "endpoint_percent": float(endpoint_percent),
            "labeled_rows": int(len(labeled)),
            "complete_sessions": session_count,
            "split_strategy": split.strategy,
            "train_rows": int(len(split.train)),
            "test_rows": int(len(split.test)),
            "numeric_features": numeric_cols,
            "categorical_features": categorical_cols,
            "models": results,
            "artifact_saved": artifact_path is not None,
            "artifact_path": str(artifact_path) if artifact_path else None,
            "metadata_path": str(metadata_path) if metadata_path else None,
        }
    )


def predict_runtime(
    features: dict[str, Any],
    *,
    plugged: bool | None = None,
    os_seconds_left: int | None = None,
    bundle: dict[str, Any] | None = None,
    model_dir: Any = None,
    endpoint_percent: float = DEFAULT_ENDPOINT_PERCENT,
    capacity_mwh: int | float | None = None,
) -> dict[str, Any]:
    """Predict remaining battery runtime with a tiered honest fallback chain."""
    if plugged is True:
        return {
            "status": "charging",
            "source": "not_applicable",
            "prediction_origin": "charging_suppressed",
            "is_provisional": False,
            "endpoint_percent": float(endpoint_percent),
            "model_name": None,
            "predicted_seconds": None,
            "hours": None,
            "minutes": None,
            "formatted": None,
            "confidence": "high",
            "uncertainty_minutes": None,
            "reason": "Device is plugged in / charging; discharging runtime prediction does not apply.",
        }

    loaded_bundle = bundle
    if loaded_bundle is None and model_dir is not None:
        loaded_bundle, _ = load_artifact(model_dir, RUNTIME_ARTIFACT_NAME)

    if loaded_bundle is not None and "pipeline" in loaded_bundle:
        numeric_cols = loaded_bundle["numeric_features"]
        categorical_cols = loaded_bundle["categorical_features"]
        row_df = _prepare_feature_frame(pd.DataFrame([features]), numeric_cols, categorical_cols)
        pipeline: Pipeline = loaded_bundle["pipeline"]
        t0 = time.perf_counter()
        raw_pred = float(pipeline.predict(row_df)[0])
        latency_ms = (time.perf_counter() - t0) * 1000.0
        pred_sec = max(0.0, raw_pred)
        hours, minutes, formatted = format_duration_hours_minutes(pred_sec)
        mae_sec = loaded_bundle.get("test_mae_seconds")
        r2_val = loaded_bundle.get("test_r2")
        is_provisional = bool(loaded_bundle.get("is_provisional", False))
        model_endpoint = float(loaded_bundle.get("endpoint_percent", endpoint_percent))
        confidence = "low" if is_provisional else _runtime_confidence(r2_val, features, numeric_cols)
        uncertainty_min = round(float(mae_sec) / 60.0, 1) if mae_sec is not None else None
        return {
            "status": "provisional" if is_provisional else "ready",
            "source": "estimated" if is_provisional else "predicted",
            "prediction_origin": "provisional_ml_model" if is_provisional else "ml_model",
            "is_provisional": is_provisional,
            "target_type": loaded_bundle.get("target_type", "observed"),
            "endpoint_percent": model_endpoint,
            "model_name": loaded_bundle.get("model_name"),
            "predicted_seconds": round(pred_sec, 1),
            "hours": hours,
            "minutes": minutes,
            "formatted": formatted,
            "confidence": confidence,
            "uncertainty_minutes": uncertainty_min,
            "inference_ms": round(latency_ms, 3),
            "reason": (
                f"Provisional ML estimate trained on partial discharge sessions (to <= {model_endpoint:g}% SOC). "
                "Will automatically upgrade once complete discharge sessions are collected."
                if is_provisional
                else f"ML model prediction using trained local runtime regressor (to <= {model_endpoint:g}% SOC)."
            ),
        }

    # Fallback 1: observed instantaneous discharge rate (% per hour).
    percent = features.get("percent")
    rate = features.get("discharge_rate_percent_per_hour")
    if percent is not None and rate is not None and float(rate) > 0:
        est_sec = max(0.0, (float(percent) - endpoint_percent) / float(rate) * 3600.0)
        hours, minutes, formatted = format_duration_hours_minutes(est_sec)
        return {
            "status": "fallback",
            "source": "estimated",
            "prediction_origin": "discharge_rate_estimate",
            "is_provisional": False,
            "endpoint_percent": float(endpoint_percent),
            "model_name": "discharge_rate_fallback",
            "predicted_seconds": round(est_sec, 1),
            "hours": hours,
            "minutes": minutes,
            "formatted": formatted,
            "confidence": "low",
            "uncertainty_minutes": None,
            "reason": (
                "No trained ML runtime model is available yet. Returning a rough estimate "
                f"from current battery percentage and observed discharge rate to <= {endpoint_percent:g}% SOC."
            ),
        }

    # Fallback 2: hardware wattage estimate when WMI exposes both rate_mw and capacity_mwh.
    rate_mw = features.get("rate_mw")
    if (
        percent is not None
        and rate_mw is not None
        and capacity_mwh is not None
        and float(capacity_mwh) > 0
        and abs(float(rate_mw)) > 0
    ):
        usable_pct = max(0.0, float(percent) - endpoint_percent)
        remaining_mwh = float(capacity_mwh) * (usable_pct / 100.0)
        est_sec = (remaining_mwh / abs(float(rate_mw))) * 3600.0
        hours, minutes, formatted = format_duration_hours_minutes(est_sec)
        return {
            "status": "fallback",
            "source": "estimated",
            "prediction_origin": "hardware_wattage_estimate",
            "is_provisional": False,
            "endpoint_percent": float(endpoint_percent),
            "model_name": "hardware_wattage_fallback",
            "predicted_seconds": round(est_sec, 1),
            "hours": hours,
            "minutes": minutes,
            "formatted": formatted,
            "confidence": "low",
            "uncertainty_minutes": None,
            "reason": (
                "No trained ML runtime model is available yet. Returning a physics-based estimate "
                f"from hardware discharge wattage and battery capacity to <= {endpoint_percent:g}% SOC."
            ),
        }

    # Fallback 3: OS-reported remaining time estimate (explicitly labeled estimated).
    if os_seconds_left is not None and os_seconds_left >= 0:
        hours, minutes, formatted = format_duration_hours_minutes(float(os_seconds_left))
        return {
            "status": "fallback",
            "source": "estimated",
            "prediction_origin": "os_battery_estimate",
            "is_provisional": False,
            "endpoint_percent": float(endpoint_percent),
            "model_name": "os_battery_estimate",
            "predicted_seconds": float(os_seconds_left),
            "hours": hours,
            "minutes": minutes,
            "formatted": formatted,
            "confidence": "low",
            "uncertainty_minutes": None,
            "reason": (
                "No trained ML runtime model is available yet. Returning the Windows/OS "
                "battery time estimate, which is not a ground-truth ML prediction."
            ),
        }

    return {
        "status": "insufficient_data",
        "source": "unavailable",
        "prediction_origin": "unavailable",
        "is_provisional": False,
        "endpoint_percent": float(endpoint_percent),
        "model_name": None,
        "predicted_seconds": None,
        "hours": None,
        "minutes": None,
        "formatted": None,
        "confidence": "none",
        "uncertainty_minutes": None,
        "reason": (
            "No trained ML runtime model exists yet and no discharge rate, hardware wattage, "
            "or OS remaining-time estimate is available."
        ),
    }


def _runtime_confidence(
    r2_score_value: float | None,
    features: dict[str, Any],
    expected_numeric: list[str],
) -> str:
    if not expected_numeric:
        return "low"
    present_ratio = sum(1 for col in expected_numeric if features.get(col) is not None) / len(expected_numeric)
    if r2_score_value is not None and r2_score_value >= 0.75 and present_ratio >= 0.7:
        return "high"
    if r2_score_value is not None and r2_score_value >= 0.4 and present_ratio >= 0.5:
        return "medium"
    return "low"
