import { Info } from "lucide-react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { EmptyState } from "../components/EmptyState";
import { StatusStrip } from "../components/StatusStrip";
import type { AdvisorScanPayload, HistoryPayload, HistoryRange } from "../types/api";
import { formatAxisTime, formatMwh } from "../utils/format";

interface AnalyticsPageProps {
  scan: AdvisorScanPayload | null;
  history: HistoryPayload;
  range: HistoryRange;
  onRangeChange: (range: HistoryRange) => void;
}

export function AnalyticsPage({ scan, history, range, onRangeChange }: AnalyticsPageProps) {
  const health = scan?.battery_health?.current_health;
  const forecast = scan?.battery_health?.degradation_forecast;

  const dischargeData = history.charge_history.map((point) => ({
    label: formatAxisTime(point.timestamp, range),
    percent: point.percent,
  }));

  const utilData = history.system_utilization.map((point) => ({
    label: formatAxisTime(point.timestamp, range),
    cpu: point.cpu_percent,
    ram: point.memory_percent,
  }));

  const capacityScatter = [
    ...(health?.design_capacity_mwh
      ? [{ x: 1, y: health.design_capacity_mwh, name: "Design Capacity" }]
      : []),
    ...(health?.full_charge_capacity_mwh
      ? [{ x: 2, y: health.full_charge_capacity_mwh, name: "Full Charge Capacity" }]
      : []),
  ];

  const sessionData = history.daily_sessions.map((item) => ({
    date: item.date.slice(5),
    Discharging: item.discharging_hours,
    Charging: item.charging_hours,
  }));

  const rangeButtons: Array<{ id: HistoryRange; label: string }> = [
    { id: "8h", label: "8h" },
    { id: "24h", label: "24h" },
    { id: "7d", label: "7 days" },
    { id: "30d", label: "30 days" },
  ];

  return (
    <>
      <StatusStrip scan={scan} showCapacityRow />

      {/* Row 2: Battery Discharge Area Chart + Capacity History */}
      <section className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="bs-card p-5 lg:col-span-8">
          <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
            <h2 className="text-[17px] font-bold text-ink-primary">
              Battery Discharge (Analytics)
            </h2>
            <div className="inline-flex items-center gap-1 bg-surface-bg p-1 rounded-lg border border-surface-border">
              {rangeButtons.map((btn) => (
                <button
                  key={btn.id}
                  type="button"
                  onClick={() => onRangeChange(btn.id)}
                  className={`px-3 py-1 rounded-md text-xs font-semibold transition-colors ${
                    range === btn.id
                      ? "bg-brand text-white"
                      : "text-ink-primary hover:bg-white"
                  }`}
                >
                  {btn.label}
                </button>
              ))}
            </div>
          </div>

          {dischargeData.length >= 2 ? (
            <div className="h-[240px] w-full">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={dischargeData} margin={{ top: 10, right: 12, left: -12, bottom: 0 }}>
                  <defs>
                    <linearGradient id="bsAnalyticsGrad" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#00896b" stopOpacity={0.22} />
                      <stop offset="95%" stopColor="#00896b" stopOpacity={0.02} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e9efef" vertical={false} />
                  <XAxis dataKey="label" tick={{ fontSize: 11, fill: "#7c8d95" }} axisLine={false} tickLine={false} />
                  <YAxis domain={[0, 100]} tickFormatter={(v) => `${v}%`} tick={{ fontSize: 11, fill: "#7c8d95" }} axisLine={false} tickLine={false} />
                  <Tooltip formatter={(val: number) => [`${val.toFixed(1)}%`, "Battery Charge"]} />
                  <Area type="monotone" dataKey="percent" stroke="#00896b" strokeWidth={2.5} fill="url(#bsAnalyticsGrad)" />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <EmptyState
              title="Insufficient discharge history"
              description="Collect multiple battery samples within the selected time window to visualize real discharge curves."
              className="h-[240px]"
            />
          )}
        </div>

        <div className="bs-card p-5 lg:col-span-4 flex flex-col justify-between">
          <div>
            <h2 className="text-[17px] font-bold text-ink-primary mb-2">Capacity History</h2>
            {capacityScatter.length > 0 ? (
              <>
                <div className="h-[150px] w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <ScatterChart margin={{ top: 10, right: 10, left: -10, bottom: 0 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#e9efef" />
                      <XAxis type="number" dataKey="x" domain={[0, 3]} hide />
                      <YAxis
                        type="number"
                        dataKey="y"
                        tick={{ fontSize: 11, fill: "#7c8d95" }}
                        domain={["dataMin - 2000", "dataMax + 2000"]}
                      />
                      <Tooltip formatter={(val: number) => [`${val.toLocaleString()} mWh`, "Capacity"]} />
                      <Scatter data={capacityScatter} fill="#00896b" />
                    </ScatterChart>
                  </ResponsiveContainer>
                </div>
                <div className="space-y-1.5 text-xs text-ink-secondary mt-2">
                  <p>
                    <strong className="text-ink-primary">Design Capacity:</strong>{" "}
                    {formatMwh(health?.design_capacity_mwh)}
                  </p>
                  <p>
                    <strong className="text-ink-primary">Full Charge Capacity:</strong>{" "}
                    {formatMwh(health?.full_charge_capacity_mwh)}
                  </p>
                </div>
              </>
            ) : (
              <EmptyState
                title="Capacity unavailable"
                description="Your firmware has not exposed capacity fields in the current scan."
                className="h-[180px]"
              />
            )}
          </div>

          <div className="mt-3 flex items-start gap-2 p-3 rounded-xl bg-brand-soft/60 border border-brand-border text-xs text-ink-primary">
            <Info className="w-4 h-4 text-brand shrink-0 mt-0.5" />
            <span>
              {forecast?.status === "ready"
                ? `Forecast ready: ${forecast.slope_percent_per_month?.toFixed(2)}% per month trend.`
                : "Not enough history for degradation forecast."}
            </span>
          </div>
        </div>
      </section>

      {/* Row 3: System Utilization + Charging vs Discharging Sessions */}
      <section className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="bs-card p-5">
          <h2 className="text-[17px] font-bold text-ink-primary mb-3">System Utilization</h2>
          {utilData.length >= 2 ? (
            <div className="h-[220px] w-full">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={utilData} margin={{ top: 10, right: 12, left: -12, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e9efef" vertical={false} />
                  <XAxis dataKey="label" tick={{ fontSize: 11, fill: "#7c8d95" }} axisLine={false} tickLine={false} />
                  <YAxis domain={[0, 100]} tickFormatter={(v) => `${v}%`} tick={{ fontSize: 11, fill: "#7c8d95" }} axisLine={false} tickLine={false} />
                  <Tooltip />
                  <Legend wrapperStyle={{ fontSize: "12px" }} />
                  <Line type="monotone" dataKey="cpu" name="CPU Utilization" stroke="#2563eb" strokeWidth={2} dot={false} connectNulls />
                  <Line type="monotone" dataKey="ram" name="RAM Utilization" stroke="#7c3aed" strokeWidth={2} dot={false} connectNulls />
                </LineChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <EmptyState
              title="Insufficient utilization history"
              description="Collect at least two system readings in the selected range to display CPU and RAM trends."
              className="h-[220px]"
            />
          )}
        </div>

        <div className="bs-card p-5">
          <h2 className="text-[17px] font-bold text-ink-primary mb-3">
            Charging vs. Discharging Sessions
          </h2>
          {sessionData.length >= 1 ? (
            <div className="h-[220px] w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={sessionData} margin={{ top: 10, right: 12, left: -12, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e9efef" vertical={false} />
                  <XAxis dataKey="date" tick={{ fontSize: 11, fill: "#7c8d95" }} axisLine={false} tickLine={false} />
                  <YAxis tick={{ fontSize: 11, fill: "#7c8d95" }} axisLine={false} tickLine={false} />
                  <Tooltip formatter={(val: number) => [`${val.toFixed(2)} hrs`, ""]} />
                  <Legend wrapperStyle={{ fontSize: "12px" }} />
                  <Bar dataKey="Discharging" name="Discharging (on battery)" fill="#00896b" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="Charging" name="Charging (plugged in)" fill="#8ce0c8" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <EmptyState
              title="Insufficient session history"
              description="Daily charging vs. discharging duration bars appear once consecutive samples are logged in SQLite."
              className="h-[220px]"
            />
          )}
        </div>
      </section>
    </>
  );
}
