interface HealthGaugeProps {
  healthPercent: number | null | undefined;
}

export function HealthGauge({ healthPercent }: HealthGaugeProps) {
  const size = 168;
  const stroke = 14;
  const radius = (size - stroke) / 2;
  const circumference = 2 * Math.PI * radius;
  const valid = typeof healthPercent === "number" && Number.isFinite(healthPercent);
  const clamped = valid ? Math.max(0, Math.min(100, healthPercent)) : 0;
  const offset = circumference * (1 - clamped / 100);

  return (
    <div className="relative flex items-center justify-center shrink-0" style={{ width: size, height: size }}>
      <svg width={size} height={size} className="-rotate-90">
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke="#e6ecec"
          strokeWidth={stroke}
        />
        {valid && (
          <circle
            cx={size / 2}
            cy={size / 2}
            r={radius}
            fill="none"
            stroke="#00896b"
            strokeWidth={stroke}
            strokeLinecap="round"
            strokeDasharray={circumference}
            strokeDashoffset={offset}
            className="transition-all duration-500"
          />
        )}
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center">
        <span className="text-[36px] font-bold leading-none text-ink-primary">
          {valid ? `${Math.round(healthPercent)}%` : "N/A"}
        </span>
        <span className="text-sm font-medium text-ink-secondary mt-1.5">Health</span>
      </div>
    </div>
  );
}
