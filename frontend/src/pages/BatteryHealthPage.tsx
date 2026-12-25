import {
  Activity,
  BatteryCharging,
  CalendarClock,
  Info,
  PlugZap,
  RefreshCw,
  Thermometer,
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
import { HealthGauge } from "../components/HealthGauge";
import { ProgressBar } from "../components/ProgressBar";
import { StatusStrip } from "../components/StatusStrip";
import type { AdvisorScanPayload, HistoryPayload } from "../types/api";
import { formatMwh, formatPlugged, formatShortDate } from "../utils/format";

interface BatteryHealthPageProps {
  scan: AdvisorScanPayload | null;
  history: HistoryPayload;
}

export function BatteryHealthPage({ scan, history }: BatteryHealthPageProps) {
  const snap = scan?.snapshot_summary;
  const health = scan?.battery_health?.current_health;
  const forecast = scan?.battery_health?.degradation_forecast;
  const habits = history.charging_habits;

  const capacityData = history.capacity_history.map((point) => ({
    label: formatShortDate(point.timestamp),
    full: point.full_charge_capacity_mwh,
    design: point.design_capacity_mwh,
  }));

  const wearPct =
    health?.degradation_percent !== null && health?.degradation_percent !== undefined
      ? `${Math.round(health.degradation_percent)}%`
      : "Not available";

  return (
    <>
      <StatusStrip scan={scan} />

      {/* Row 2: Health Donut Hero + Hardware Details */}
      <section className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="bs-card p-6 lg:col-span-8 flex flex-col sm:flex-row items-center gap-7">
          <HealthGauge healthPercent={health?.health_percent} />

          <div className="flex-1 min-w-0 w-full">
            <h2 className="text-[22px] font-bold text-ink-primary">
              {health?.health_percent !== null && health?.health_percent !== undefined
                ? `Battery Health is ${Math.round(health.health_percent)}%`
                : "Battery Health Not Available"}
            </h2>
            <p className="text-sm text-ink-secondary mt-1.5 leading-relaxed">
              {health?.source === "measured"
                ? `Your battery can currently hold ${formatMwh(health.full_charge_capacity_mwh)} out of its design capacity of ${formatMwh(health.design_capacity_mwh)}, which is ${Math.round(health.health_percent ?? 0)}% of the original capacity. This indicates ${wearPct} wear from normal use.`
                : health?.reason ??
                  "Run 'Analyse My Battery' to query design and full-charge capacity from your device firmware."}
            </p>

            <div className="mt-5 space-y-3.5">
              <div>
                <div className="flex items-center justify-between text-xs font-semibold mb-1.5">
                  <span className="text-ink-primary">Design Capacity</span>
                  <span className="text-ink-secondary">{formatMwh(health?.design_capacity_mwh)}</span>
                </div>
                <ProgressBar value={health?.design_capacity_mwh ? 100 : 0} />
              </div>

              <div>
                <div className="flex items-center justify-between text-xs font-semibold mb-1.5">
                  <span className="text-ink-primary">Full Charge Capacity</span>
                  <span className="text-ink-secondary">{formatMwh(health?.full_charge_capacity_mwh)}</span>
                </div>
                <ProgressBar
                  value={health?.full_charge_capacity_mwh ?? 0}
                  max={health?.design_capacity_mwh ?? 100}
                />
              </div>
            </div>
          </div>
        </div>

        <div className="bs-card p-5 lg:col-span-4 flex flex-col justify-center divide-y divide-surface-border/70">
          {[
            { icon: Activity, label: "Wear", value: wearPct },
            { icon: PlugZap, label: "Charging State", value: formatPlugged(snap?.plugged) },
            {
              icon: RefreshCw,
              label: "Cycle Count",
              value:
                health?.cycle_count !== null && health?.cycle_count !== undefined
                  ? String(health.cycle_count)
                  : "Not available",
            },
            {
              icon: Thermometer,
              label: "Thermal Zone",
              value:
                snap?.thermal_zone_celsius !== null && snap?.thermal_zone_celsius !== undefined
                  ? `${snap.thermal_zone_celsius.toFixed(1)} °C`
                  : "Not available",
            },
          ].map(({ icon: Icon, label, value }) => (
            <div key={label} className="flex items-center justify-between py-3.5 first:pt-1 last:pb-1">
              <div className="flex items-center gap-2.5 text-sm text-ink-primary">
                <Icon className="w-4 h-4 text-ink-secondary" />
                <span>{label}</span>
              </div>
              <span className="text-sm font-semibold text-ink-primary">{value}</span>
            </div>
          ))}
        </div>
      </section>

      {/* Row 3: Full Charge Capacity Trend + Charging Habits */}
      <section className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="bs-card p-5 lg:col-span-8">
          <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
            <h2 className="text-[17px] font-bold text-ink-primary">Full Charge Capacity Trend</h2>
            <Badge tone={forecast?.status === "ready" ? "emerald" : "slate"}>
              <Info className="w-3.5 h-3.5 mr-1" />
              {forecast?.status === "ready"
                ? "Degradation forecast ready"
                : "Not enough history for forecast"}
            </Badge>
          </div>

          {capacityData.length >= 2 ? (
            <div className="h-[220px] w-full">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={capacityData} margin={{ top: 10, right: 12, left: 0, bottom: 0 }}>
                  <defs>
                    <linearGradient id="bsCapGrad" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#00896b" stopOpacity={0.22} />
                      <stop offset="95%" stopColor="#00896b" stopOpacity={0.02} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e9efef" vertical={false} />
                  <XAxis dataKey="label" tick={{ fontSize: 11, fill: "#7c8d95" }} axisLine={false} tickLine={false} />
                  <YAxis
                    tick={{ fontSize: 11, fill: "#7c8d95" }}
                    axisLine={false}
                    tickLine={false}
                    domain={["dataMin - 1000", "dataMax + 1000"]}
                  />
                  <Tooltip
                    formatter={(val: number) => [`${val.toLocaleString()} mWh`, "Full Charge Capacity"]}
                    contentStyle={{ borderRadius: "10px", border: "1px solid #e2e8e8", fontSize: "12px" }}
                  />
                  <Area
                    type="monotone"
                    dataKey="full"
                    stroke="#00896b"
                    strokeWidth={2.5}
                    fill="url(#bsCapGrad)"
                    dot={{ r: 3.5, fill: "#00896b" }}
                  />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <EmptyState
              title="Insufficient capacity history"
              description="Collect battery capacity observations across multiple days to plot full-charge capacity trends and enable degradation forecasting."
              className="h-[220px]"
            />
          )}
        </div>

        <div className="bs-card p-5 lg:col-span-4">
          <h2 className="text-[17px] font-bold text-ink-primary mb-4">Charging Habits</h2>

          {habits.status === "ready" ? (
            <div className="space-y-4">
              <div className="flex items-start gap-3">
                <div className="w-9 h-9 rounded-lg bg-brand-soft text-brand flex items-center justify-center shrink-0">
                  <BatteryCharging className="w-4 h-4" />
                </div>
                <div>
                  <p className="text-sm font-semibold text-ink-primary">Typical charge range</p>
                  <p className="text-xs text-ink-secondary mt-0.5">{habits.typical_charge_range}</p>
                </div>
              </div>
              <div className="flex items-start gap-3">
                <div className="w-9 h-9 rounded-lg bg-brand-soft text-brand flex items-center justify-center shrink-0">
                  <Zap className="w-4 h-4" />
                </div>
                <div>
                  <p className="text-sm font-semibold text-ink-primary">Charging pattern</p>
                  <p className="text-xs text-ink-secondary mt-0.5">{habits.charging_pattern}</p>
                </div>
              </div>
              <div className="flex items-start gap-3">
                <div className="w-9 h-9 rounded-lg bg-brand-soft text-brand flex items-center justify-center shrink-0">
                  <CalendarClock className="w-4 h-4" />
                </div>
                <div>
                  <p className="text-sm font-semibold text-ink-primary">Observation frequency</p>
                  <p className="text-xs text-ink-secondary mt-0.5">{habits.charging_frequency}</p>
                </div>
              </div>
            </div>
          ) : (
            <EmptyState
              title="Insufficient data"
              description={`At least 5 battery observations are needed to summarize charging habits (${habits.observation_count} recorded so far).`}
            />
          )}
        </div>
      </section>
    </>
  );
}
