export function formatPercent(value: number | null | undefined, digits = 0): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "Not available";
  return `${value.toFixed(digits)}%`;
}

export function formatMwh(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "Not available";
  return `${Math.round(value).toLocaleString()} mWh`;
}

export function formatWatts(rateMw: number | null | undefined): string {
  if (rateMw === null || rateMw === undefined || Number.isNaN(rateMw)) return "Not available";
  return `${(Math.abs(rateMw) / 1000).toFixed(1)} W`;
}

export function formatMemoryMb(mb: number | null | undefined): string {
  if (mb === null || mb === undefined || Number.isNaN(mb)) return "Not available";
  if (mb >= 1024) return `${(mb / 1024).toFixed(2)} GB`;
  return `${Math.round(mb)} MB`;
}

export function formatPlugged(plugged: boolean | null | undefined): string {
  if (plugged === true) return "Plugged in";
  if (plugged === false) return "Unplugged";
  return "Not available";
}

export function formatScanTime(iso: string | null | undefined): string {
  if (!iso) return "Not scanned yet";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "Unknown";
  return date.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
}

export function formatAxisTime(iso: string, range: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  if (range === "7d" || range === "30d") {
    return date.toLocaleDateString([], { month: "short", day: "numeric" });
  }
  return date.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
}

export function formatShortDate(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleDateString([], { month: "short", day: "numeric" });
}

export function runtimeSourceLabel(source?: string, isProvisional?: boolean): string {
  if (source === "predicted") return "ML Prediction";
  if (source === "estimated" && isProvisional) return "Provisional ML";
  if (source === "estimated") return "Fallback Estimate";
  if (source === "not_applicable") return "On AC Power";
  return "Unavailable";
}
