import {
  Battery,
  ChevronRight,
  Clock,
  Cpu,
  Heart,
  Leaf,
  MemoryStick,
  SlidersHorizontal,
  Zap,
} from "lucide-react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Badge } from "../components/Badge";
import { EmptyState } from "../components/EmptyState";
import { ProgressBar } from "../components/ProgressBar";
import type { AdvisorScanPayload, HistoryPayload, HistoryRange, PageId } from "../types/api";
import {
  formatAxisTime,
  formatMwh,
  formatPercent,
  formatPlugged,
  formatWatts,
  runtimeSourceLabel,
} from "../utils/format";

interface OverviewPageProps {
  scan: AdvisorScanPayload | null;
  history: HistoryPayload;
  range: HistoryRange;
  onRangeChange: (range: HistoryRange) => void;
  onNavigate: (page: PageId) => void;
}

export function OverviewPage({
  scan,
  history,
  range,
  onRangeChange,
  onNavigate,
}: OverviewPageProps) {
  const snap = scan?.snapshot_summary;
  const health = scan?.battery_health?.current_health;
  const runtime = scan?.runtime_prediction;
  const topApps = (scan?.application_analysis?.top_applications ?? []).slice(0, 3);
  const topRecs = (scan?.recommendations?.recommendations ?? []).slice(0, 2);

  const chartData = history.charge_history.map((point) => ({
    label: formatAxisTime(point.timestamp, range),
    percent: point.percent,
    timestamp: point.timestamp,
  }));

  const runtimeLabel = runtimeSourceLabel(runtime?.source, runtime?.is_provisional);

  return (
    <>
      {/* Row 1: 4 Primary KPI Cards */}
      <section className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        <div className="bs-card p-5">
          <div className="flex items-start gap-3.5">
            <div className="w-11 h-11 rounded-xl bg-brand-soft flex items-center justify-center text-brand shrink-0">
              <Battery className="w-5 h-5" />
            </div>
            <div className="min-w-0">
              <p className="text-xs font-medium text-ink-secondary">Charge</p>
              <p className="text-[28px] font-bold leading-tight text-ink-primary mt-0.5">
                {formatPercent(snap?.battery_percent)}
              </p>
            </div>
          </div>
          <ProgressBar value={snap?.battery_percent} className="mt-4" />
        </div>

        <div className="bs-card p-5">
          <div className="flex items-start gap-3.5">
            <div className="w-11 h-11 rounded-xl bg-brand-soft flex items-center justify-center text-brand shrink-0">
              <Heart className="w-5 h-5" />
            </div>
            <div className="min-w-0">
              <div className="flex items-center gap-2">
                <p className="text-xs font-medium text-ink-secondary">Battery Health</p>
                {health?.source === "measured" && <Badge tone="emerald">Measured</Badge>}
              </div>
              <p className="text-[28px] font-bold leading-tight text-ink-primary mt-0.5">
                {health?.health_percent !== null && health?.health_percent !== undefined
                  ? `${Math.round(health.health_percent)}%`
                  : "N/A"}
              </p>
            </div>
          </div>
          <ProgressBar value={health?.health_percent} className="mt-4" />
        </div>

        <div className="bs-card p-5">
          <div className="flex items-start gap-3.5">
            <div className="w-11 h-11 rounded-xl bg-brand-soft flex items-center justify-center text-brand shrink-0">
              <Clock className="w-5 h-5" />
            </div>
            <div className="min-w-0">
              <p className="text-xs font-medium text-ink-secondary">Estimated Runtime</p>
              <p className="text-[28px] font-bold leading-tight text-ink-primary mt-0.5">
                {runtime?.formatted ?? (snap?.plugged ? "On AC" : "N/A")}
              </p>
            </div>
          </div>
          <div className="mt-3">
            <Badge tone={runtime?.source === "predicted" ? "emerald" : "slate"}>
              {runtimeLabel}
            </Badge>
          </div>
        </div>

        <div className="bs-card p-5">
          <div className="flex items-start gap-3.5">
            <div className="w-11 h-11 rounded-xl bg-brand-soft flex items-center justify-center text-brand shrink-0">
              <Zap className="w-5 h-5" />
            </div>
            <div className="min-w-0">
              <p className="text-xs font-medium text-ink-secondary">Discharge</p>
              <p className="text-[28px] font-bold leading-tight text-ink-primary mt-0.5">
                {snap?.rate_mw !== null && snap?.rate_mw !== undefined
                  ? formatWatts(snap.rate_mw)
                  : "N/A"}
              </p>
            </div>
          </div>
          <p className="text-xs text-ink-muted mt-3">
            {snap?.rate_mw !== null && snap?.rate_mw !== undefined
              ? "Measured hardware rate"
              : "Not exposed by firmware"}
          </p>
        </div>
      </section>

      {/* Row 2: Charge History + System Activity */}
      <section className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="bs-card p-5 lg:col-span-8">
          <div className="flex flex-wrap items-start justify-between gap-3 mb-3">
            <div>
              <h2 className="text-[17px] font-bold text-ink-primary">Charge History</h2>
              <p className="text-xs text-ink-secondary mt-0.5">Battery charge level over time</p>
            </div>
            <select
              value={range}
              onChange={(e) => onRangeChange(e.target.value as HistoryRange)}
              className="text-xs font-medium text-ink-primary bg-white border border-surface-border rounded-lg px-3 py-1.5 outline-none focus:border-brand"
              aria-label="Select charge history range"
            >
              <option value="8h">Last 8 Hours</option>
              <option value="24h">Last 24 Hours</option>
              <option value="7d">Last 7 Days</option>
              <option value="30d">Last 30 Days</option>
            </select>
          </div>

          {chartData.length >= 2 ? (
            <div className="h-[220px] w-full">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={chartData} margin={{ top: 10, right: 12, left: -12, bottom: 0 }}>
                  <defs>
                    <linearGradient id="bsChargeGrad" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#00896b" stopOpacity={0.22} />
                      <stop offset="95%" stopColor="#00896b" stopOpacity={0.02} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e9efef" vertical={false} />
                  <XAxis dataKey="label" tick={{ fontSize: 11, fill: "#7c8d95" }} axisLine={false} tickLine={false} />
                  <YAxis
                    domain={[0, 100]}
                    tickFormatter={(v) => `${v}%`}
                    tick={{ fontSize: 11, fill: "#7c8d95" }}
                    axisLine={false}
                    tickLine={false}
                  />
                  <Tooltip
                    formatter={(val: number) => [`${val.toFixed(1)}%`, "Charge"]}
                    contentStyle={{
                      borderRadius: "10px",
                      border: "1px solid #e2e8e8",
                      fontSize: "12px",
                    }}
                  />
                  <Area
                    type="monotone"
                    dataKey="percent"
                    stroke="#00896b"
                    strokeWidth={2.5}
                    fill="url(#bsChargeGrad)"
                    activeDot={{ r: 5, fill: "#00896b", stroke: "#fff", strokeWidth: 2 }}
                  />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <EmptyState
              title="Insufficient charge history"
              description="Run 'Analyse My Battery' or background monitoring to record real charge observations over time."
              className="h-[220px]"
            />
          )}
        </div>

        <div className="bs-card p-5 lg:col-span-4 flex flex-col justify-between">
          <div>
            <h2 className="text-[17px] font-bold text-ink-primary">System Activity</h2>
            <p className="text-xs text-ink-secondary mt-0.5">Current system resource usage</p>
          </div>

          <div className="space-y-6 my-auto py-4">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-xl bg-[#f1f5f5] flex items-center justify-center text-ink-secondary shrink-0">
                <Cpu className="w-5 h-5" />
              </div>
              <div className="flex-1 min-w-0">
                <div className="flex items-center justify-between text-sm mb-1.5">
                  <span className="font-semibold text-ink-primary">CPU</span>
                  <span className="font-semibold text-ink-primary">
                    {snap?.cpu_percent !== null && snap?.cpu_percent !== undefined
                      ? `${Math.round(snap.cpu_percent)}%`
                      : "N/A"}
                  </span>
                </div>
                <ProgressBar value={snap?.cpu_percent} />
              </div>
            </div>

            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-xl bg-brand-soft flex items-center justify-center text-brand shrink-0">
                <MemoryStick className="w-5 h-5" />
              </div>
              <div className="flex-1 min-w-0">
                <div className="flex items-center justify-between text-sm mb-1.5">
                  <span className="font-semibold text-ink-primary">RAM</span>
                  <span className="font-semibold text-ink-primary">
                    {snap?.memory_percent !== null && snap?.memory_percent !== undefined
                      ? `${Math.round(snap.memory_percent)}%`
                      : "N/A"}
                  </span>
                </div>
                <ProgressBar value={snap?.memory_percent} />
              </div>
            </div>
          </div>

          <p className="text-[11px] text-ink-muted">
            Activity percentages only — not direct power measurements.
          </p>
        </div>
      </section>

      {/* Row 3: Compact 4-Stat Strip */}
      <section className="bs-card px-5 py-3.5">
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 divide-y sm:divide-y-0 lg:divide-x divide-surface-border">
          <div>
            <p className="text-xs text-ink-secondary">Charging State</p>
            <p className="text-[15px] font-bold text-ink-primary mt-0.5">
              {formatPlugged(snap?.plugged)}
            </p>
          </div>
          <div className="lg:pl-5">
            <p className="text-xs text-ink-secondary">Power Mode</p>
            <p className="text-[15px] font-bold text-ink-primary mt-0.5">
              {snap?.power_mode ?? "Not available"}
            </p>
          </div>
          <div className="lg:pl-5">
            <p className="text-xs text-ink-secondary">Design Capacity</p>
            <p className="text-[15px] font-bold text-ink-primary mt-0.5">
              {formatMwh(health?.design_capacity_mwh)}
            </p>
          </div>
          <div className="lg:pl-5">
            <p className="text-xs text-ink-secondary">Full Charge Capacity</p>
            <p className="text-[15px] font-bold text-ink-primary mt-0.5">
              {formatMwh(health?.full_charge_capacity_mwh)}
            </p>
          </div>
        </div>
      </section>

      {/* Row 4: Top Resource-Intensive Applications + AI Recommendations */}
      <section className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="bs-card p-5 lg:col-span-7">
          <div className="flex items-start justify-between gap-2 mb-3">
            <div>
              <h2 className="text-[17px] font-bold text-ink-primary">
                Top Resource-Intensive Applications
              </h2>
              <p className="text-xs text-ink-secondary mt-0.5">
                Ranked by current resource activity (not directly measured wattage)
              </p>
            </div>
            <button
              type="button"
              onClick={() => onNavigate("applications")}
              className="text-xs font-semibold text-brand hover:underline whitespace-nowrap"
            >
              View all
            </button>
          </div>

          {topApps.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead>
                  <tr>
                    <th className="bs-table-th w-8">#</th>
                    <th className="bs-table-th">Application</th>
                    <th className="bs-table-th">CPU Usage</th>
                    <th className="bs-table-th">Estimated Impact</th>
                  </tr>
                </thead>
                <tbody>
                  {topApps.map((app, index) => (
                    <tr key={app.name}>
                      <td className="bs-table-td text-ink-secondary">{index + 1}</td>
                      <td className="bs-table-td font-semibold">{app.name}</td>
                      <td className="bs-table-td">
                        {app.cpu_percent_sum !== null && app.cpu_percent_sum !== undefined
                          ? `${app.cpu_percent_sum.toFixed(1)}%`
                          : "N/A"}
                      </td>
                      <td className="bs-table-td">
                        <Badge
                          tone={
                            app.is_protected
                              ? "blue"
                              : app.impact_level === "high"
                              ? "red"
                              : app.impact_level === "moderate"
                              ? "amber"
                              : "emerald"
                          }
                        >
                          {app.is_protected
                            ? "Protected"
                            : `${app.impact_level} activity`}
                        </Badge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <EmptyState
              title="No application snapshot yet"
              description="Click 'Analyse My Battery' to inspect live running applications."
            />
          )}
        </div>

        <div className="bs-card p-5 lg:col-span-5">
          <div className="flex items-start justify-between gap-2 mb-3">
            <div>
              <h2 className="text-[17px] font-bold text-ink-primary">AI Recommendations</h2>
              <p className="text-xs text-ink-secondary mt-0.5">
                Top actionable insights grounded in your telemetry
              </p>
            </div>
            <button
              type="button"
              onClick={() => onNavigate("recommendations")}
              className="text-xs font-semibold text-brand hover:underline whitespace-nowrap"
            >
              View all
            </button>
          </div>

          {topRecs.length > 0 ? (
            <div className="space-y-3">
              {topRecs.map((rec) => {
                const Icon = rec.category.includes("power") || rec.category.includes("brightness")
                  ? SlidersHorizontal
                  : Leaf;
                return (
                  <button
                    key={rec.id}
                    type="button"
                    onClick={() => onNavigate("recommendations")}
                    className="w-full flex items-center gap-3 p-3.5 rounded-xl border border-surface-border hover:border-brand-border hover:bg-brand-soft/30 transition-colors text-left"
                  >
                    <div className="w-10 h-10 rounded-xl bg-brand-soft text-brand flex items-center justify-center shrink-0">
                      <Icon className="w-5 h-5" />
                    </div>
                    <div className="flex-1 min-w-0">
                      <p className="text-sm font-bold text-ink-primary truncate">{rec.title}</p>
                      <p className="text-xs text-ink-secondary line-clamp-2 mt-0.5">
                        {rec.reason}
                      </p>
                    </div>
                    <ChevronRight className="w-4 h-4 text-ink-muted shrink-0" />
                  </button>
                );
              })}
            </div>
          ) : (
            <EmptyState
              title="No active recommendations"
              description={
                scan
                  ? "No optimization actions are triggered by the current telemetry snapshot."
                  : "Click 'Analyse My Battery' to generate personalized insights."
              }
            />
          )}
        </div>
      </section>
    </>
  );
}
