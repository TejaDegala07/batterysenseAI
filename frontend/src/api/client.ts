import type {
  AlertsState,
  DashboardResponse,
  HistoryPayload,
  HistoryRange,
  ReportHistoryItem,
  UISettings,
  WhatIfResult,
} from "../types/api";

const API_BASE = "";

function getDesktopToken(): string {
  if (typeof window === "undefined") return "";
  try {
    const params = new URLSearchParams(window.location.search);
    return params.get("token") ?? "";
  } catch {
    return "";
  }
}

function appendToken(url: string): string {
  const token = getDesktopToken();
  if (!token) return url;
  const sep = url.includes("?") ? "&" : "?";
  return `${url}${sep}token=${encodeURIComponent(token)}`;
}

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const token = getDesktopToken();
  const headers: Record<string, string> = {
    ...((init?.headers as Record<string, string> | undefined) ?? {}),
  };
  if (token) {
    headers["X-BatterySense-Token"] = token;
  }
  const response = await fetch(`${API_BASE}${url}`, {
    ...init,
    headers,
  });
  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const err = (await response.json()) as { error?: string };
      if (err.error) message = err.error;
    } catch {
      // Ignore parse error; use default message.
    }
    throw new Error(message);
  }
  return (await response.json()) as T;
}

export function fetchLatestDashboard(range: HistoryRange): Promise<DashboardResponse> {
  return requestJson<DashboardResponse>(`/api/dashboard/latest?range=${encodeURIComponent(range)}`);
}

export function runBatteryScan(range: HistoryRange): Promise<DashboardResponse> {
  return requestJson<DashboardResponse>(`/api/scan?range=${encodeURIComponent(range)}`, {
    method: "POST",
  });
}

export function fetchHistory(range: HistoryRange): Promise<HistoryPayload> {
  return requestJson<HistoryPayload>(`/api/history?range=${encodeURIComponent(range)}`);
}

export function runWhatIfSimulation(payload: {
  target_brightness_percent?: number | null;
  target_power_mode?: string | null;
  include_running_apps: boolean;
}): Promise<WhatIfResult> {
  return requestJson<WhatIfResult>("/api/what-if", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function fetchAlerts(): Promise<AlertsState> {
  return requestJson<AlertsState>("/api/alerts");
}

export function acknowledgeAlerts(uids: string[]): Promise<AlertsState> {
  return requestJson<AlertsState>("/api/alerts/acknowledge", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ uids }),
  });
}

export function fetchReports(): Promise<{ reports: ReportHistoryItem[] }> {
  return requestJson<{ reports: ReportHistoryItem[] }>("/api/reports");
}

export function generatePdfReport(payload: {
  start_date: string | null;
  end_date: string | null;
  sections: string[];
}): Promise<{ report: ReportHistoryItem; reports: ReportHistoryItem[] }> {
  return requestJson<{ report: ReportHistoryItem; reports: ReportHistoryItem[] }>(
    "/api/reports/generate",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }
  );
}

export function fetchSettings(): Promise<{ settings: UISettings }> {
  return requestJson<{ settings: UISettings }>("/api/settings");
}

export function saveSettings(
  updates: Partial<UISettings>
): Promise<{ settings: UISettings; background_monitoring_active: boolean }> {
  return requestJson<{ settings: UISettings; background_monitoring_active: boolean }>(
    "/api/settings",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(updates),
    }
  );
}

export function reportDownloadUrl(filename: string): string {
  return appendToken(`${API_BASE}/api/reports/download/${encodeURIComponent(filename)}`);
}

export function csvExportUrl(): string {
  return appendToken(`${API_BASE}/api/export/csv`);
}
