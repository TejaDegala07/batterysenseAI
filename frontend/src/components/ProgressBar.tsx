interface ProgressBarProps {
  value: number | null | undefined;
  max?: number;
  className?: string;
  heightClass?: string;
}

export function ProgressBar({
  value,
  max = 100,
  className = "",
  heightClass = "h-2.5",
}: ProgressBarProps) {
  const numeric = typeof value === "number" && Number.isFinite(value) ? value : 0;
  const pct = Math.max(0, Math.min(100, (numeric / max) * 100));

  return (
    <div
      className={`w-full rounded-full bg-[#e6ecec] overflow-hidden ${heightClass} ${className}`}
      role="progressbar"
      aria-valuenow={Math.round(pct)}
      aria-valuemin={0}
      aria-valuemax={100}
    >
      <div
        className="h-full rounded-full bg-brand transition-all duration-300"
        style={{ width: `${pct}%` }}
      />
    </div>
  );
}
