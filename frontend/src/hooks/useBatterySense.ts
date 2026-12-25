import { useCallback, useEffect, useState } from "react";
import { fetchHistory, fetchLatestDashboard, runBatteryScan } from "../api/client";
import type {
  AdvisorScanPayload,
  AlertsState,
  HistoryPayload,
  HistoryRange,
  UISettings,
} from "../types/api";

const EMPTY_HISTORY: HistoryPayload = {
  range: "24h",
  charge_history: [],
  system_utilization: [],
  capacity_history: [],
  daily_sessions: [],
  charging_habits: {
    status: "insufficient_data",
    typical_charge_range: null,
    charging_pattern: null,
    charging_frequency: null,
    observation_count: 0,
  },
  counts: { battery_rows: 0, system_rows: 0 },
};

const EMPTY_ALERTS: AlertsState = {
  active_count: 0,
  warnings_count: 0,
  info_count: 0,
  acknowledged_count_total: 0,
  resolved_count: 0,
  active_alerts: [],
  resolved_history: [],
};

export function useBatterySense() {
  const [scan, setScan] = useState<AdvisorScanPayload | null>(null);
  const [history, setHistory] = useState<HistoryPayload>(EMPTY_HISTORY);
  const [alertsState, setAlertsState] = useState<AlertsState>(EMPTY_ALERTS);
  const [settings, setSettings] = useState<UISettings | null>(null);
  const [range, setRange] = useState<HistoryRange>("8h");
  const [loading, setLoading] = useState(true);
  const [scanning, setScanning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [scanMessage, setScanMessage] = useState<string | null>(null);

  const loadLatest = useCallback(async (selectedRange: HistoryRange) => {
    try {
      setError(null);
      const data = await fetchLatestDashboard(selectedRange);
      setScan(data.latest_scan);
      setHistory(data.history);
      if (data.alerts_state) setAlertsState(data.alerts_state);
      if (data.settings) setSettings(data.settings);
    } catch (err) {
      setError(
        err instanceof Error
          ? `${err.message}. Start the local API with 'batterysense-api'.`
          : "Unable to connect to the local BatterySense backend."
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadLatest(range);
  }, []); // Initial load only; range changes fetch history below.

  const changeRange = useCallback(async (nextRange: HistoryRange) => {
    setRange(nextRange);
    try {
      setError(null);
      const data = await fetchHistory(nextRange);
      setHistory(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load history.");
    }
  }, []);

  const analyseBattery = useCallback(async () => {
    setScanning(true);
    setError(null);
    setScanMessage("Collecting live system telemetry and running BatterySense analysis...");
    try {
      const data = await runBatteryScan(range);
      setScan(data.latest_scan);
      setHistory(data.history);
      if (data.alerts_state) setAlertsState(data.alerts_state);
      if (data.settings) setSettings(data.settings);
      const retrained = data.latest_scan?.metadata?.auto_retrain?.retrained;
      setScanMessage(
        retrained
          ? "Scan complete — personalized ML models updated automatically."
          : "Scan complete."
      );
    } catch (err) {
      setScanMessage(null);
      setError(err instanceof Error ? err.message : "Battery scan failed.");
    } finally {
      setScanning(false);
    }
  }, [range]);

  return {
    scan,
    history,
    alertsState,
    setAlertsState,
    settings,
    setSettings,
    range,
    loading,
    scanning,
    error,
    scanMessage,
    changeRange,
    analyseBattery,
  };
}
