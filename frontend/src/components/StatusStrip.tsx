import { Battery, Clock, Heart, PlugZap, Scale, Zap } from "lucide-react";
import type { AdvisorScanPayload } from "../types/api";
import { formatMwh, formatPercent, formatPlugged, formatWatts } from "../utils/format";

interface StatusStripProps {
  scan: AdvisorScanPayload | null;
  showCapacityRow?: boolean;
}

export function StatusStrip({ scan, showCapacityRow = false }: StatusStripProps) {
  const snap = scan?.snapshot_summary;
  const health = scan?.battery_health?.current_health;
  const runtime = scan?.runtime_prediction;

  const items = [
    {
      icon: Battery,
      value: formatPercent(snap?.battery_percent),
      label: "Charge",
    },
    {
      icon: Heart,
      value: formatPercent(health?.health_percent),
      label: "Health",
    },
    {
      icon: Clock,
      value: runtime?.formatted ?? (snap?.plugged ? "Charging" : "Unavailable"),
      label: "Est. Runtime",
    },
    {
      icon: PlugZap,
      value: formatPlugged(snap?.plugged),
      label: "Power Status",
    },
    {
      icon: Scale,
      value: snap?.power_mode ?? "Not available",
      label: "Power Mode",
    },
    {
      icon: Zap,
      value: formatWatts(snap?.rate_mw),
      label: "Discharge",
    },
  ];

  return (
    <section className="bs-card px-5 py-3.5">
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-4 divide-y sm:divide-y-0 lg:divide-x divide-surface-border">
        {items.map(({ icon: Icon, value, label }, idx) => (
          <div
            key={label}
            className={`flex items-center gap-3 ${idx > 0 ? "lg:pl-4" : ""}`}
          >
            <Icon className="w-5 h-5 text-brand shrink-0" />
            <div className="min-w-0">
              <p className="text-[15px] font-bold text-ink-primary truncate">{value}</p>
              <p className="text-xs text-ink-secondary">{label}</p>
            </div>
          </div>
        ))}
      </div>
      {showCapacityRow && (
        <div className="mt-3 pt-2.5 border-t border-surface-border/70 flex flex-wrap items-center gap-x-6 gap-y-1 text-xs text-ink-secondary">
          <span>
            Design capacity:{" "}
            <strong className="text-ink-primary font-semibold">
              {formatMwh(health?.design_capacity_mwh)}
            </strong>
          </span>
          <span>
            Full charge capacity:{" "}
            <strong className="text-ink-primary font-semibold">
              {formatMwh(health?.full_charge_capacity_mwh)}
            </strong>
          </span>
        </div>
      )}
    </section>
  );
}
