import { useMemo, useState } from "react";
import { AlertTriangle, Bell, Info } from "lucide-react";
import { acknowledgeAlerts } from "../api/client";
import { Badge, type BadgeTone } from "../components/Badge";
import { EmptyState } from "../components/EmptyState";
import { StatusStrip } from "../components/StatusStrip";
import type { AdvisorScanPayload, AlertsState, PersistedAlert } from "../types/api";
import { formatScanTime } from "../utils/format";

interface AlertsPageProps {
  scan: AdvisorScanPayload | null;
  alertsState: AlertsState;
  onAlertsUpdated: (next: AlertsState) => void;
}

export function AlertsPage({ scan, alertsState, onAlertsUpdated }: AlertsPageProps) {
  const [tab, setTab] = useState<"active" | "resolved">("active");
  const [severityFilter, setSeverityFilter] = useState<string>("all");
  const [categoryFilter, setCategoryFilter] = useState<string>("all");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const [ackError, setAckError] = useState<string | null>(null);

  const sourceList: PersistedAlert[] =
    tab === "active" ? alertsState.active_alerts : alertsState.resolved_history;

  const categories = useMemo(
    () => Array.from(new Set(sourceList.map((a) => a.category))).sort(),
    [sourceList]
  );

  const filtered = useMemo(
    () =>
      sourceList.filter((a) => {
        if (severityFilter !== "all" && a.severity !== severityFilter) return false;
        if (categoryFilter !== "all" && a.category !== categoryFilter) return false;
        return true;
      }),
    [sourceList, severityFilter, categoryFilter]
  );

  const ackableUids = filtered.filter((a) => a.state === "active").map((a) => a.uid);

  const toggleRow = (uid: string) => {
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(uid)) next.delete(uid);
      else next.add(uid);
      return next;
    });
  };

  const toggleAll = () => {
    if (selected.size === ackableUids.length && ackableUids.length > 0) {
      setSelected(new Set());
    } else {
      setSelected(new Set(ackableUids));
    }
  };

  const handleAcknowledge = async (uids: string[]) => {
    if (uids.length === 0) return;
    setBusy(true);
    setAckError(null);
    try {
      const updated = await acknowledgeAlerts(uids);
      onAlertsUpdated(updated);
      setSelected(new Set());
    } catch (err) {
      setAckError(err instanceof Error ? err.message : "Failed to acknowledge alerts.");
    } finally {
      setBusy(false);
    }
  };

  const sevTone = (sev: string): BadgeTone => {
    if (sev === "critical") return "red";
    if (sev === "warning") return "amber";
    return "blue";
  };

  return (
    <>
      <StatusStrip scan={scan} showCapacityRow />

      {/* Row 2: 3 Summary KPI Cards */}
      <section className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <div className="bs-card p-5 flex items-center gap-4">
          <div className="w-11 h-11 rounded-xl bg-brand-soft text-brand flex items-center justify-center shrink-0">
            <Bell className="w-5 h-5" />
          </div>
          <div>
            <p className="text-xs text-ink-secondary">Active alerts</p>
            <p className="text-2xl font-bold text-ink-primary">{alertsState.active_count}</p>
          </div>
        </div>

        <div className="bs-card p-5 flex items-center gap-4">
          <div className="w-11 h-11 rounded-xl bg-[#fef5e4] text-[#9b6100] flex items-center justify-center shrink-0">
            <AlertTriangle className="w-5 h-5" />
          </div>
          <div>
            <p className="text-xs text-ink-secondary">Warnings</p>
            <p className="text-2xl font-bold text-ink-primary">{alertsState.warnings_count}</p>
          </div>
        </div>

        <div className="bs-card p-5 flex items-center gap-4">
          <div className="w-11 h-11 rounded-xl bg-[#eaf2fe] text-[#175cd3] flex items-center justify-center shrink-0">
            <Info className="w-5 h-5" />
          </div>
          <div>
            <p className="text-xs text-ink-secondary">Information</p>
            <p className="text-2xl font-bold text-ink-primary">{alertsState.info_count}</p>
          </div>
        </div>
      </section>

      {/* Row 3: Tabs + Filters + Table */}
      <section className="bs-card p-5">
        <div className="flex items-center gap-6 border-b border-surface-border mb-4">
          <button
            type="button"
            onClick={() => {
              setTab("active");
              setSelected(new Set());
            }}
            className={`pb-2.5 text-sm font-semibold border-b-2 transition-colors ${
              tab === "active"
                ? "border-brand text-brand"
                : "border-transparent text-ink-secondary hover:text-ink-primary"
            }`}
          >
            Active Alerts ({alertsState.active_alerts.length})
          </button>
          <button
            type="button"
            onClick={() => {
              setTab("resolved");
              setSelected(new Set());
            }}
            className={`pb-2.5 text-sm font-semibold border-b-2 transition-colors ${
              tab === "resolved"
                ? "border-brand text-brand"
                : "border-transparent text-ink-secondary hover:text-ink-primary"
            }`}
          >
            Resolved History ({alertsState.resolved_count})
          </button>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
          <div className="flex flex-wrap items-center gap-3 text-sm">
            <div className="flex items-center gap-2">
              <span className="text-ink-secondary font-medium">Severity</span>
              <select
                value={severityFilter}
                onChange={(e) => setSeverityFilter(e.target.value)}
                className="bg-white border border-surface-border rounded-xl px-3 py-1.5 text-xs font-medium outline-none focus:border-brand"
              >
                <option value="all">All Severities</option>
                <option value="critical">Critical</option>
                <option value="warning">Warning</option>
                <option value="info">Information</option>
              </select>
            </div>
            <div className="flex items-center gap-2">
              <span className="text-ink-secondary font-medium">Category</span>
              <select
                value={categoryFilter}
                onChange={(e) => setCategoryFilter(e.target.value)}
                className="bg-white border border-surface-border rounded-xl px-3 py-1.5 text-xs font-medium outline-none focus:border-brand"
              >
                <option value="all">All Categories</option>
                {categories.map((cat) => (
                  <option key={cat} value={cat}>
                    {cat.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase())}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {tab === "active" && (
            <button
              type="button"
              disabled={selected.size === 0 || busy}
              onClick={() => void handleAcknowledge(Array.from(selected))}
              className="px-4 py-1.5 rounded-xl border border-surface-border text-xs font-semibold text-ink-primary hover:bg-surface-bg disabled:opacity-40"
            >
              Acknowledge Selected ({selected.size})
            </button>
          )}
        </div>

        {ackError && (
          <div className="mb-3 px-3.5 py-2 rounded-xl bg-[#fdecec] border border-[#f5c7c4] text-[#912018] text-xs">
            {ackError}
          </div>
        )}

        {filtered.length > 0 ? (
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead>
                <tr>
                  {tab === "active" && (
                    <th className="bs-table-th w-10">
                      <input
                        type="checkbox"
                        checked={ackableUids.length > 0 && selected.size === ackableUids.length}
                        onChange={toggleAll}
                        className="accent-brand w-4 h-4 rounded"
                      />
                    </th>
                  )}
                  <th className="bs-table-th">Severity</th>
                  <th className="bs-table-th">Description</th>
                  <th className="bs-table-th">Timestamp</th>
                  {tab === "active" && <th className="bs-table-th text-right">Action</th>}
                </tr>
              </thead>
              <tbody>
                {filtered.map((alert) => (
                  <tr key={alert.uid}>
                    {tab === "active" && (
                      <td className="bs-table-td">
                        <input
                          type="checkbox"
                          disabled={alert.state !== "active"}
                          checked={selected.has(alert.uid)}
                          onChange={() => toggleRow(alert.uid)}
                          className="accent-brand w-4 h-4 rounded"
                        />
                      </td>
                    )}
                    <td className="bs-table-td">
                      <Badge tone={sevTone(alert.severity)}>
                        {alert.severity.charAt(0).toUpperCase() + alert.severity.slice(1)}
                      </Badge>
                    </td>
                    <td className="bs-table-td">
                      <div className="flex flex-wrap items-center gap-2">
                        <p className="font-bold text-ink-primary">{alert.title}</p>
                        {alert.state === "acknowledged" && <Badge tone="slate">Acknowledged</Badge>}
                        {alert.state === "resolved" && <Badge tone="emerald">Resolved</Badge>}
                      </div>
                      <p className="text-xs text-ink-secondary mt-0.5">{alert.message}</p>
                    </td>
                    <td className="bs-table-td text-xs text-ink-secondary whitespace-nowrap">
                      {formatScanTime(alert.last_seen_at || alert.created_at)}
                    </td>
                    {tab === "active" && (
                      <td className="bs-table-td text-right">
                        {alert.state === "active" ? (
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => void handleAcknowledge([alert.uid])}
                            className="px-3 py-1 rounded-lg border border-brand text-brand text-xs font-semibold hover:bg-brand-soft"
                          >
                            Acknowledge
                          </button>
                        ) : (
                          <span className="text-xs text-ink-muted">Acknowledged</span>
                        )}
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <EmptyState
            title={tab === "active" ? "No active alerts" : "No resolved alert history yet"}
            description={
              tab === "active"
                ? "BatterySense AI has not detected any issues matching the current filters."
                : "Previously active alerts appear here once the underlying condition genuinely clears."
            }
          />
        )}
      </section>
    </>
  );
}
