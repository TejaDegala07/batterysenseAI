import { Loader2, Play } from "lucide-react";
import { formatScanTime } from "../utils/format";

interface HeaderProps {
  title: string;
  subtitle?: string;
  lastScanIso?: string | null;
  scanning: boolean;
  onAnalyse: () => void;
}

export function Header({ title, subtitle, lastScanIso, scanning, onAnalyse }: HeaderProps) {
  return (
    <header className="flex flex-wrap items-center justify-between gap-4 pb-4">
      <div>
        <h1 className="text-[28px] font-bold leading-tight text-ink-primary tracking-tight">
          {title}
        </h1>
        {subtitle && (
          <p className="text-sm text-ink-secondary mt-0.5">{subtitle}</p>
        )}
      </div>

      <div className="flex items-center gap-4">
        <span className="text-sm text-ink-secondary whitespace-nowrap">
          Last scan {formatScanTime(lastScanIso)}
        </span>
        <button
          type="button"
          onClick={onAnalyse}
          disabled={scanning}
          className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-brand hover:bg-brand-hover disabled:opacity-70 text-white text-sm font-semibold shadow-sm transition-colors whitespace-nowrap"
        >
          {scanning ? (
            <>
              <Loader2 className="w-4 h-4 animate-spin" />
              Analysing...
            </>
          ) : (
            <>
              <Play className="w-3.5 h-3.5 fill-current" />
              Analyse My Battery
            </>
          )}
        </button>
      </div>
    </header>
  );
}
