import {
  BarChart3,
  BatteryCharging,
  Bell,
  FileText,
  Heart,
  Home,
  LayoutGrid,
  Power,
  Settings,
  SlidersHorizontal,
  Sparkles,
} from "lucide-react";
import type { PageId } from "../types/api";

interface SidebarProps {
  activePage: PageId;
  onSelectPage: (page: PageId) => void;
}

const NAV_ITEMS: Array<{ id: PageId; label: string; icon: typeof Home; implemented: boolean }> = [
  { id: "overview", label: "Overview", icon: Home, implemented: true },
  { id: "battery-health", label: "Battery Health", icon: Heart, implemented: true },
  { id: "applications", label: "Applications", icon: LayoutGrid, implemented: true },
  { id: "startup-apps", label: "Startup Apps", icon: Power, implemented: true },
  { id: "analytics", label: "Analytics", icon: BarChart3, implemented: true },
  { id: "recommendations", label: "AI Recommendations", icon: Sparkles, implemented: true },
  { id: "what-if", label: "What-If Analysis", icon: SlidersHorizontal, implemented: true },
  { id: "alerts", label: "Alerts", icon: Bell, implemented: true },
  { id: "reports", label: "Reports", icon: FileText, implemented: true },
  { id: "settings", label: "Settings", icon: Settings, implemented: true },
];

export function Sidebar({ activePage, onSelectPage }: SidebarProps) {
  return (
    <aside className="w-[232px] shrink-0 bg-white border-r border-surface-border min-h-screen flex flex-col px-3.5 py-5">
      <button
        type="button"
        onClick={() => onSelectPage("overview")}
        className="flex items-center gap-2.5 px-2 mb-7 text-left"
      >
        <div className="w-8 h-8 rounded-lg bg-brand-soft border border-brand-border flex items-center justify-center text-brand">
          <BatteryCharging className="w-5 h-5" />
        </div>
        <span className="text-[17px] font-bold tracking-tight text-ink-primary">
          BatterySense AI
        </span>
      </button>

      <nav className="flex flex-col gap-1" aria-label="Primary navigation">
        {NAV_ITEMS.map(({ id, label, icon: Icon }) => {
          const active = activePage === id;
          return (
            <button
              key={id}
              type="button"
              onClick={() => onSelectPage(id)}
              className={`flex items-center gap-3 px-3 py-2.5 rounded-xl text-[14px] transition-colors text-left ${
                active
                  ? "bg-brand-soft text-brand font-semibold"
                  : "text-ink-primary hover:bg-surface-bg font-medium"
              }`}
            >
              <Icon
                className={`w-[18px] h-[18px] shrink-0 ${
                  active ? "text-brand" : "text-ink-secondary"
                }`}
              />
              <span className="truncate">{label}</span>
            </button>
          );
        })}
      </nav>
    </aside>
  );
}
