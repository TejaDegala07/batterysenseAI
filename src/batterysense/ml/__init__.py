"""Phase 3 machine learning, anomaly detection, application analysis, and explainability."""

from batterysense.ml.anomaly import detect_drain_anomaly, train_anomaly_detector
from batterysense.ml.applications import analyze_applications, analyze_startup_applications
from batterysense.ml.explainability import explain_runtime_prediction
from batterysense.ml.health import analyze_battery_health, compute_current_health
from batterysense.ml.runtime import predict_runtime, train_runtime_models
from batterysense.ml.service import BatterySenseMLService, snapshot_to_features

__all__ = [
    "BatterySenseMLService",
    "analyze_applications",
    "analyze_battery_health",
    "analyze_startup_applications",
    "compute_current_health",
    "detect_drain_anomaly",
    "explain_runtime_prediction",
    "predict_runtime",
    "snapshot_to_features",
    "train_anomaly_detector",
    "train_runtime_models",
]
