"""Explainable AI module using SHAP with transparent model-native fallbacks.

Produces structured JSON-serializable explanations for Phase 4's recommendation engine
and the planned React desktop dashboard.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from batterysense.ml.runtime import _prepare_feature_frame
from batterysense.ml.schemas import json_safe


def _clean_feature_name(raw_name: str) -> str:
    for prefix in ("num__", "cat__"):
        if raw_name.startswith(prefix):
            return raw_name[len(prefix):]
    return raw_name


def explain_runtime_prediction(
    features: dict[str, Any],
    bundle: dict[str, Any] | None,
    *,
    top_k: int = 5,
) -> dict[str, Any]:
    """Compute local and global feature attributions for a runtime prediction."""
    if bundle is None or "pipeline" not in bundle:
        return {
            "status": "insufficient_data",
            "method": "unavailable",
            "base_value_seconds": None,
            "local_contributions": [],
            "global_importance": [],
            "drain_factors": [],
            "reason": "No trained runtime model is available for SHAP explanation.",
        }

    pipeline = bundle["pipeline"]
    numeric_cols: list[str] = bundle.get("numeric_features", [])
    categorical_cols: list[str] = bundle.get("categorical_features", [])
    background_df: pd.DataFrame | None = bundle.get("background")

    row_df = _prepare_feature_frame(pd.DataFrame([features]), numeric_cols, categorical_cols)
    preprocessor = pipeline.named_steps["preprocess"]
    model = pipeline.named_steps["model"]

    try:
        X_row = preprocessor.transform(row_df)
        raw_names = list(preprocessor.get_feature_names_out())
        feature_names = [_clean_feature_name(name) for name in raw_names]
    except Exception as exc:
        return {
            "status": "error",
            "method": "unavailable",
            "base_value_seconds": None,
            "local_contributions": [],
            "global_importance": [],
            "drain_factors": [],
            "reason": f"Unable to preprocess feature row for explanation: {exc}",
        }

    # Attempt SHAP first; gracefully fall back to native model importances/coefficients.
    shap_result = _try_shap(model, X_row, feature_names, preprocessor, background_df)
    if shap_result is not None:
        base_value, contribs = shap_result
        method = "shap"
    else:
        base_value, contribs = _fallback_attributions(model, X_row, feature_names)
        method = "model_native_fallback"

    ranked_local = sorted(contribs, key=lambda item: abs(item["contribution_seconds"]), reverse=True)[:top_k]
    global_imp = _global_importance(model, feature_names, top_k=top_k)
    drain_factors = [
        item for item in ranked_local
        if item["contribution_seconds"] < 0
    ]

    return json_safe(
        {
            "status": "ready",
            "method": method,
            "model_name": bundle.get("model_name"),
            "base_value_seconds": round(float(base_value), 2) if base_value is not None else None,
            "local_contributions": ranked_local,
            "global_importance": global_imp,
            "drain_factors": drain_factors,
            "note": (
                "Negative contributions reduce predicted remaining runtime (associated with faster drain). "
                "Positive contributions extend predicted remaining runtime."
            ),
        }
    )


def _try_shap(
    model: Any,
    X_row: np.ndarray,
    feature_names: list[str],
    preprocessor: Any,
    background_df: pd.DataFrame | None,
) -> tuple[float | None, list[dict[str, Any]]] | None:
    try:
        import shap

        model_cls = type(model).__name__.lower()
        if "forest" in model_cls or "xgb" in model_cls or "tree" in model_cls:
            explainer = shap.TreeExplainer(model)
            values = explainer.shap_values(X_row)
            expected = explainer.expected_value
        elif "linear" in model_cls and background_df is not None and not background_df.empty:
            X_bg = preprocessor.transform(background_df)
            explainer = shap.LinearExplainer(model, X_bg)
            values = explainer.shap_values(X_row)
            expected = explainer.expected_value
        else:
            return None

        row_vals = np.asarray(values, dtype=float).reshape(-1)
        base_val = float(np.asarray(expected, dtype=float).reshape(-1)[0])
        contribs = [
            {
                "feature": name,
                "contribution_seconds": round(float(contrib), 2),
                "contribution_minutes": round(float(contrib) / 60.0, 2),
                "effect": "increases_runtime" if contrib > 0 else "reduces_runtime" if contrib < 0 else "neutral",
            }
            for name, contrib in zip(feature_names, row_vals)
        ]
        return base_val, contribs
    except Exception:
        return None


def _fallback_attributions(
    model: Any,
    X_row: np.ndarray,
    feature_names: list[str],
) -> tuple[float | None, list[dict[str, Any]]]:
    row = np.asarray(X_row, dtype=float).reshape(-1)
    if hasattr(model, "coef_"):
        coefs = np.asarray(model.coef_, dtype=float).reshape(-1)
        intercept = float(getattr(model, "intercept_", 0.0))
        contribs = [
            {
                "feature": name,
                "contribution_seconds": round(float(c * x), 2),
                "contribution_minutes": round(float(c * x) / 60.0, 2),
                "effect": "increases_runtime" if (c * x) > 0 else "reduces_runtime" if (c * x) < 0 else "neutral",
            }
            for name, c, x in zip(feature_names, coefs, row)
        ]
        return intercept, contribs
    if hasattr(model, "feature_importances_"):
        importances = np.asarray(model.feature_importances_, dtype=float).reshape(-1)
        contribs = [
            {
                "feature": name,
                "contribution_seconds": 0.0,
                "contribution_minutes": 0.0,
                "importance": round(float(imp), 4),
                "effect": "directional_unavailable_in_fallback",
            }
            for name, imp in zip(feature_names, importances)
        ]
        return None, contribs
    return None, []


def _global_importance(model: Any, feature_names: list[str], *, top_k: int = 5) -> list[dict[str, Any]]:
    scores: np.ndarray | None = None
    if hasattr(model, "feature_importances_"):
        scores = np.asarray(model.feature_importances_, dtype=float).reshape(-1)
    elif hasattr(model, "coef_"):
        scores = np.abs(np.asarray(model.coef_, dtype=float).reshape(-1))
    if scores is None or len(scores) != len(feature_names):
        return []
    total = float(scores.sum())
    pairs = sorted(zip(feature_names, scores), key=lambda pair: pair[1], reverse=True)[:top_k]
    return [
        {
            "feature": name,
            "importance": round(float(val / total) if total > 0 else 0.0, 4),
        }
        for name, val in pairs
    ]
