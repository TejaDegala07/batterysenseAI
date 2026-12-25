"""Unified Phase 4 advisor integrating ML analysis, recommendations, alerts, and what-if."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from batterysense.ml.schemas import DEFAULT_ENDPOINT_PERCENT, json_safe
from batterysense.ml.service import BatterySenseMLService, snapshot_to_features
from batterysense.models import MonitorSnapshot
from batterysense.preprocessing.pipeline import PipelineResult
from batterysense.recommendations.alerts import generate_smart_alerts
from batterysense.recommendations.engine import generate_recommendations
from batterysense.recommendations.whatif import generate_default_scenarios


class BatterySenseAdvisorService:
    """One-click Phase 4 advisor returning React-ready JSON without modifying system state."""

    def __init__(self, model_dir: Path | str | None = None) -> None:
        self.ml_service = BatterySenseMLService(model_dir=model_dir)

    def advise_snapshot(
        self,
        snapshot: MonitorSnapshot,
        *,
        history: PipelineResult | None = None,
        endpoint_percent: float = DEFAULT_ENDPOINT_PERCENT,
        auto_retrain: bool = True,
        min_new_rows_for_retrain: int = 10,
        top_n_apps: int = 10,
    ) -> dict[str, Any]:
        """Run full Phase 3 ML analysis + Phase 4 recommendations, alerts, and what-if scenarios."""
        analysis = self.ml_service.analyze_snapshot(
            snapshot,
            history=history,
            top_n_apps=top_n_apps,
            endpoint_percent=endpoint_percent,
            auto_retrain=auto_retrain,
            min_new_rows_for_retrain=min_new_rows_for_retrain,
        )
        baseline_features = snapshot_to_features(snapshot, history=history)
        return self.advise_from_analysis(
            analysis,
            baseline_features=baseline_features,
            history=history,
            endpoint_percent=endpoint_percent,
        )

    def advise_from_analysis(
        self,
        analysis: dict[str, Any],
        *,
        baseline_features: dict[str, Any] | None = None,
        history: PipelineResult | None = None,
        endpoint_percent: float = DEFAULT_ENDPOINT_PERCENT,
    ) -> dict[str, Any]:
        """Attach Phase 4 recommendations, alerts, and what-if simulations to a Phase 3 analysis."""
        features = baseline_features if baseline_features is not None else analysis.get("snapshot_summary", {})
        rec_report = generate_recommendations(analysis, history=history)
        alerts = generate_smart_alerts(analysis)
        scenarios = generate_default_scenarios(
            analysis,
            baseline_features=features,
            runtime_bundle=self.ml_service._runtime_bundle,
            endpoint_percent=endpoint_percent,
        )
        return json_safe(
            {
                **analysis,
                "recommendations": rec_report,
                "smart_alerts": {
                    "total_alerts": len(alerts),
                    "alerts": alerts,
                },
                "what_if_analysis": {
                    "total_scenarios": len(scenarios),
                    "scenarios": scenarios,
                    "mode": (
                        "ml_model_simulation"
                        if self.ml_service._runtime_bundle is not None
                        else "heuristic_estimate"
                    ),
                },
            }
        )
