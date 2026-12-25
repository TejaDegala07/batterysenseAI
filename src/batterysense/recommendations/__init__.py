"""Phase 4 personalized recommendation engine, smart alerts, and what-if analysis."""

from batterysense.recommendations.alerts import generate_smart_alerts
from batterysense.recommendations.engine import generate_recommendations
from batterysense.recommendations.safety import (
    classify_process,
    classify_startup_app,
    is_protected_process,
    is_protected_startup,
)
from batterysense.recommendations.service import BatterySenseAdvisorService
from batterysense.recommendations.whatif import generate_default_scenarios, simulate_what_if

__all__ = [
    "BatterySenseAdvisorService",
    "classify_process",
    "classify_startup_app",
    "generate_default_scenarios",
    "generate_recommendations",
    "generate_smart_alerts",
    "is_protected_process",
    "is_protected_startup",
    "simulate_what_if",
]
