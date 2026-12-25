import { Info } from "lucide-react";

interface EmptyStateProps {
  title: string;
  description: string;
  className?: string;
}

export function EmptyState({ title, description, className = "" }: EmptyStateProps) {
  return (
    <div
      className={`flex flex-col items-center justify-center text-center py-8 px-4 rounded-xl bg-surface-bg/70 border border-dashed border-surface-border ${className}`}
    >
      <div className="w-9 h-9 rounded-full bg-brand-soft text-brand flex items-center justify-center mb-2.5">
        <Info className="w-4 h-4" />
      </div>
      <p className="text-sm font-semibold text-ink-primary">{title}</p>
      <p className="text-xs text-ink-secondary mt-1 max-w-sm">{description}</p>
    </div>
  );
}
