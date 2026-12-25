export type PageId =
  | "overview"
  | "battery-health"
  | "applications"
  | "startup-apps"
  | "analytics"
  | "recommendations"
  | "what-if"
  | "alerts"
  | "reports"
  | "settings";

export type HistoryRange = "8h" | "24h" | "7d" | "30d";

export interface RuntimePrediction {
  status: string;
  source: "predicted" | "estimated" | "not_applicable" | "unavailable" | string;
  prediction_origin?: string;
  is_provisional?: boolean;
  endpoint_percent?: number;
  model_name?: string | null;
  predicted_seconds: number | null;
  hours: number | null;
  minutes: number | null;
  formatted: string | null;
  confidence: string;
  uncertainty_minutes: number | null;
  reason: string;
}

export interface CurrentHealth {
  status: string;
  source: "measured" | "unavailable" | string;
  health_percent: number | null;
  degradation_percent: number | null;
  design_capacity_mwh: number | null;
  full_charge_capacity_mwh: number | null;
  cycle_count: number | null;
  condition: string;
  note?: string;
  reason?: string;
}

export interface DegradationForecast {
  status: string;
  source: string;
  reason?: string;
  slope_percent_per_month?: number;
  estimated_months_to_80_percent?: number | null;
}

export interface ApplicationItem {
  name: string;
  process_count: number;
  cpu_percent_sum: number | null;
  memory_percent_sum: number | null;
  memory_rss_mb: number;
  is_background: boolean | null;
  activity_score: number;
  impact_level: "high" | "moderate" | "low" | "minimal" | string;
  classification?: string;
  is_protected?: boolean;
  suggested_action?: string;
  estimated_power_label: string;
}

export interface StartupEntry {
  name: string;
  source: string;
  enabled: boolean | null;
  classification?: string;
  is_protected?: boolean;
  category_label?: string;
  recommended_action?: string;
}

export interface RecommendationItem {
  id: string;
  category: string;
  priority: "high" | "medium" | "low" | string;
  title: string;
  application_name?: string;
  estimated_battery_impact: string;
  reason: string;
  suggested_action: string;
  confidence: string;
  evidence_source?: string;
  requires_user_approval: boolean;
  auto_applied: boolean;
}

export interface SmartAlert {
  id: string;
  severity: "critical" | "warning" | "info" | string;
  category: string;
  title: string;
  message: string;
  timestamp: string;
}

export interface WhatIfScenario {
  scenario: string;
  description: string;
  status: string;
  source: string;
  baseline_formatted?: string | null;
  estimated_formatted?: string | null;
  delta_minutes?: number;
  delta_percent?: number;
  reason?: string;
}

export interface AdvisorScanPayload {
  metadata: {
    schema_version: string;
    sample_id: string;
    recorded_at: string;
    local_only: boolean;
    read_only: boolean;
    endpoint_percent?: number;
    auto_retrain?: {
      retrained: boolean;
      reason?: string;
    };
    data_notes: {
      runtime_source?: string;
      runtime_origin?: string;
      health_source?: string;
      degradation_source?: string;
      anomaly_source?: string;
    };
  };
  snapshot_summary: {
    battery_percent: number | null;
    plugged: boolean | null;
    rate_mw: number | null;
    voltage_mv: number | null;
    cpu_percent: number | null;
    memory_percent: number | null;
    thermal_zone_celsius: number | null;
    screen_brightness_percent: number | null;
    power_mode: string | null;
  };
  runtime_prediction: RuntimePrediction;
  battery_health: {
    current_health: CurrentHealth;
    history_summary: {
      observation_count: number;
      span_days: number;
    };
    degradation_forecast: DegradationForecast;
  };
  drain_anomaly: {
    status: string;
    is_anomaly: boolean | null;
    anomaly_score: number | null;
    severity: string;
    reason: string;
  };
  application_analysis: {
    status: string;
    total_processes: number;
    unique_applications?: number;
    background_process_count: number;
    top_applications: ApplicationItem[];
    top_background_applications: ApplicationItem[];
    note: string;
  };
  startup_analysis: {
    status: string;
    total_entries: number;
    enabled_count: number;
    disabled_count: number;
    unknown_status_count: number;
    protected_count?: number;
    review_candidates_count?: number;
    entries: StartupEntry[];
    note: string;
  };
  explanations: {
    status: string;
    method: string;
    reason?: string;
  };
  recommendations: {
    status: string;
    total_recommendations: number;
    recommendations: RecommendationItem[];
  };
  smart_alerts: {
    total_alerts: number;
    alerts: SmartAlert[];
  };
  what_if_analysis: {
    total_scenarios: number;
    mode: string;
    scenarios: WhatIfScenario[];
  };
}

export interface HistoryPayload {
  range: HistoryRange;
  charge_history: Array<{
    timestamp: string;
    percent: number;
    plugged: boolean | null;
  }>;
  system_utilization: Array<{
    timestamp: string;
    cpu_percent: number | null;
    memory_percent: number | null;
  }>;
  capacity_history: Array<{
    timestamp: string;
    design_capacity_mwh: number | null;
    full_charge_capacity_mwh: number | null;
    health_percent: number | null;
  }>;
  daily_sessions: Array<{
    date: string;
    charging_hours: number;
    discharging_hours: number;
  }>;
  charging_habits: {
    status: "ready" | "insufficient_data" | string;
    typical_charge_range: string | null;
    charging_pattern: string | null;
    charging_frequency: string | null;
    observation_count: number;
  };
  counts: {
    battery_rows: number;
    system_rows: number;
  };
}

export interface DashboardResponse {
  latest_scan: AdvisorScanPayload | null;
  history: HistoryPayload;
  alerts_state?: AlertsState;
  settings?: UISettings;
}

export interface PersistedAlert {
  uid: string;
  alert_key: string;
  severity: "critical" | "warning" | "info" | string;
  category: string;
  title: string;
  message: string;
  state: "active" | "acknowledged" | "resolved" | string;
  created_at: string;
  last_seen_at: string;
  acknowledged_at?: string | null;
  resolved_at?: string | null;
}

export interface AlertsState {
  active_count: number;
  warnings_count: number;
  info_count: number;
  acknowledged_count_total: number;
  resolved_count: number;
  active_alerts: PersistedAlert[];
  resolved_history: PersistedAlert[];
}

export interface ReportHistoryItem {
  id: string;
  filename: string;
  created_at: string;
  start_date: string | null;
  end_date: string | null;
  sections: string[];
  size_bytes: number;
}

export interface UISettings {
  sampling_interval_seconds: number;
  background_monitoring: boolean;
  discharge_endpoint_percent: number;
  auto_retrain: boolean;
  retention_days: number;
  notify_low_battery: boolean;
  notify_high_discharge: boolean;
  notify_health_change: boolean;
}

export interface WhatIfResult {
  scenario: string;
  description: string;
  status: string;
  source: string;
  is_provisional?: boolean;
  confidence: string;
  baseline_formatted?: string | null;
  estimated_formatted?: string | null;
  delta_minutes?: number;
  delta_percent?: number;
  note?: string;
  reason?: string;
}
