"""Abnormal battery drain detection using Isolation Forest with context-aware severity."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.impute import SimpleImputer
from sklearn.metrics import confusion_matrix, f1_score, precision_score, recall_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from batterysense.ml.artifacts import load_artifact, save_artifact
from batterysense.ml.schemas import ANOMALY_NUMERIC_FEATURES, MIN_ANOMALY_ROWS, json_safe

ANOMALY_ARTIFACT_NAME = "drain_anomaly_model"


def _select_anomaly_features(frame: pd.DataFrame) -> list[str]:
    return [
        col for col in ANOMALY_NUMERIC_FEATURES
        if col in frame.columns and pd.to_numeric(frame[col], errors="coerce").notna().any()
    ]


def _prepare_matrix(frame: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    out = pd.DataFrame(index=frame.index)
    for col in columns:
        out[col] = pd.to_numeric(frame[col], errors="coerce") if col in frame.columns else np.nan
    return out


def train_anomaly_detector(
    merged: pd.DataFrame,
    *,
    model_dir: Any = None,
    min_rows: int = MIN_ANOMALY_ROWS,
    contamination: float = 0.05,
    label_column: str | None = None,
    random_state: int = 42,
) -> dict[str, Any]:
    """Train an Isolation Forest baseline on genuine discharging telemetry."""
    if merged.empty:
        return {
            "status": "insufficient_data",
            "reason": "No paired battery/system telemetry is available for anomaly baseline training.",
            "training_rows": 0,
            "min_rows_required": min_rows,
            "artifact_saved": False,
        }

    working = merged.copy()
    if "plugged" in working.columns:
        working = working.loc[working["plugged"].eq(False)].copy()
    if working.empty:
        return {
            "status": "insufficient_data",
            "reason": "No discharging observations are available for abnormal-drain baseline training.",
            "training_rows": 0,
            "min_rows_required": min_rows,
            "artifact_saved": False,
        }

    feature_cols = _select_anomaly_features(working)
    if not feature_cols:
        return {
            "status": "insufficient_data",
            "reason": "Discharging rows exist, but no usable numeric drain/workload features are present.",
            "training_rows": 0,
            "min_rows_required": min_rows,
            "artifact_saved": False,
        }

    # Require at least one discharge indicator so we don't train only on static battery percentage.
    has_discharge_signal = any(col in feature_cols for col in ("discharge_rate_percent_per_hour", "rate_mw"))
    if not has_discharge_signal:
        return {
            "status": "insufficient_data",
            "reason": (
                "Anomaly baseline requires observed discharge rate ('discharge_rate_percent_per_hour') "
                "or hardware rate ('rate_mw')."
            ),
            "training_rows": int(len(working)),
            "min_rows_required": min_rows,
            "artifact_saved": False,
        }

    if len(working) < min_rows:
        return {
            "status": "insufficient_data",
            "reason": (
                f"Abnormal drain detection requires at least {min_rows} discharging samples; "
                f"found {len(working)}."
            ),
            "training_rows": int(len(working)),
            "min_rows_required": min_rows,
            "artifact_saved": False,
        }

    X = _prepare_matrix(working, feature_cols)
    pipeline = Pipeline(
        [
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
            (
                "model",
                IsolationForest(
                    n_estimators=150,
                    contamination=contamination,
                    random_state=random_state,
                    n_jobs=1,
                ),
            ),
        ]
    )
    pipeline.fit(X)
    raw_preds = pipeline.predict(X)  # -1 = anomaly, 1 = normal
    scores = -pipeline.decision_function(X)  # higher = more anomalous

    # Compute baseline medians/IQRs so live alerts can explain *which* feature spiked.
    feature_baselines: dict[str, dict[str, float]] = {}
    for col in feature_cols:
        series = X[col].dropna()
        if series.empty:
            continue
        feature_baselines[col] = {
            "median": float(series.median()),
            "std": float(series.std()) if len(series) > 1 else 0.0,
            "p95": float(series.quantile(0.95)),
        }

    evaluation: dict[str, Any] = {
        "flagged_training_anomalies": int((raw_preds == -1).sum()),
        "flagged_fraction": round(float((raw_preds == -1).mean()), 4),
        "labeled_evaluation_available": False,
    }
    if label_column and label_column in working.columns:
        labels = pd.to_numeric(working[label_column], errors="coerce")
        valid_mask = labels.notna()
        if valid_mask.sum() >= 2:
            y_true = labels.loc[valid_mask].astype(int).to_numpy()
            y_pred = (raw_preds[valid_mask.to_numpy()] == -1).astype(int)
            evaluation.update(
                {
                    "labeled_evaluation_available": True,
                    "labeled_rows": int(valid_mask.sum()),
                    "precision": round(float(precision_score(y_true, y_pred, zero_division=0)), 4),
                    "recall": round(float(recall_score(y_true, y_pred, zero_division=0)), 4),
                    "f1": round(float(f1_score(y_true, y_pred, zero_division=0)), 4),
                    "confusion_matrix": confusion_matrix(y_true, y_pred, labels=[0, 1]).tolist(),
                }
            )

    artifact_path = None
    metadata = {
        "model_type": "drain_anomaly_isolation_forest",
        "features": feature_cols,
        "training_rows": int(len(working)),
        "contamination": contamination,
        "score_p50": float(np.median(scores)),
        "score_p95": float(np.quantile(scores, 0.95)),
        "evaluation": evaluation,
    }
    if model_dir is not None:
        bundle = {
            "pipeline": pipeline,
            "features": feature_cols,
            "feature_baselines": feature_baselines,
            "score_p50": float(np.median(scores)),
            "score_p95": float(np.quantile(scores, 0.95)),
        }
        artifact_path, _ = save_artifact(model_dir, ANOMALY_ARTIFACT_NAME, bundle, metadata)

    return json_safe(
        {
            "status": "trained",
            "model_name": "isolation_forest",
            "features": feature_cols,
            "training_rows": int(len(working)),
            "contamination": contamination,
            "evaluation": evaluation,
            "artifact_saved": artifact_path is not None,
            "artifact_path": str(artifact_path) if artifact_path else None,
        }
    )


def detect_drain_anomaly(
    features: dict[str, Any],
    *,
    plugged: bool | None = None,
    power_mode: str | None = None,
    bundle: dict[str, Any] | None = None,
    model_dir: Any = None,
) -> dict[str, Any]:
    """Score one observation for abnormal battery drain with workload/power-mode context."""
    if plugged is True:
        return {
            "status": "not_applicable",
            "source": "not_applicable",
            "is_anomaly": False,
            "anomaly_score": None,
            "severity": "none",
            "context_adjusted": False,
            "contributing_factors": [],
            "reason": "Device is plugged in / charging; drain anomaly detection is suppressed.",
        }

    loaded = bundle
    if loaded is None and model_dir is not None:
        loaded, _ = load_artifact(model_dir, ANOMALY_ARTIFACT_NAME)

    if loaded is None or "pipeline" not in loaded:
        return {
            "status": "insufficient_data",
            "source": "unavailable",
            "is_anomaly": None,
            "anomaly_score": None,
            "severity": "unknown",
            "context_adjusted": False,
            "contributing_factors": [],
            "reason": "No trained Isolation Forest baseline is available yet.",
        }

    feature_cols: list[str] = loaded["features"]
    row_df = _prepare_matrix(pd.DataFrame([features]), feature_cols)
    pipeline: Pipeline = loaded["pipeline"]

    raw_label = int(pipeline.predict(row_df)[0])  # -1 anomaly, 1 normal
    score = float(-pipeline.decision_function(row_df)[0])
    is_anomaly = raw_label == -1

    severity = _score_to_severity(score, is_anomaly)
    context_adjusted = False
    reasons: list[str] = []

    # Reduce false positives during legitimately heavy workloads or high-performance mode.
    cpu = features.get("cpu_percent")
    mode_lower = (power_mode or "").lower()
    if is_anomaly and (
        (cpu is not None and float(cpu) >= 75.0)
        or "high performance" in mode_lower
        or "best performance" in mode_lower
        or "ultimate" in mode_lower
    ):
        severity = _downgrade_severity(severity)
        context_adjusted = True
        reasons.append("Severity reduced because high CPU workload or performance power mode is active.")

    factors = _identify_spiking_factors(features, loaded.get("feature_baselines", {}))
    if is_anomaly and not factors:
        reasons.append("Combined discharge and system metrics deviated from the learned normal baseline.")

    return {
        "status": "ready",
        "source": "predicted",
        "model_name": "isolation_forest",
        "is_anomaly": bool(is_anomaly),
        "anomaly_score": round(score, 4),
        "severity": severity,
        "context_adjusted": context_adjusted,
        "contributing_factors": factors,
        "reason": " ".join(reasons) if reasons else (
            "Abnormal drain pattern detected relative to normal discharging baseline."
            if is_anomaly
            else "Battery discharge pattern is within the learned normal range."
        ),
    }


def _score_to_severity(score: float, is_anomaly: bool) -> str:
    if not is_anomaly:
        return "none"
    if score >= 0.15:
        return "high"
    if score >= 0.06:
        return "medium"
    return "low"


def _downgrade_severity(severity: str) -> str:
    order = {"high": "medium", "medium": "low", "low": "low", "none": "none"}
    return order.get(severity, severity)


def _identify_spiking_factors(
    features: dict[str, Any],
    baselines: dict[str, dict[str, float]],
) -> list[dict[str, Any]]:
    factors: list[dict[str, Any]] = []
    for name, stats in baselines.items():
        val = features.get(name)
        if val is None or not isinstance(val, (int, float)) or not np.isfinite(val):
            continue
        std = stats.get("std", 0.0)
        median = stats.get("median", 0.0)
        if std <= 1e-6:
            continue
        z_score = (float(val) - median) / std
        if abs(z_score) >= 1.5:
            factors.append(
                {
                    "feature": name,
                    "observed_value": round(float(val), 3),
                    "baseline_median": round(float(median), 3),
                    "z_score": round(float(z_score), 2),
                    "direction": "higher_than_usual" if z_score > 0 else "lower_than_usual",
                }
            )
    factors.sort(key=lambda item: abs(item["z_score"]), reverse=True)
    return factors[:5]
