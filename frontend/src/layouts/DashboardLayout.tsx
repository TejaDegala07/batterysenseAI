import type { ReactNode } from "react";
import { AlertCircle, CheckCircle2 } from "lucide-react";
import { Header } from "../components/Header";
import { Sidebar } from "../components/Sidebar";
import type { PageId } from "../types/api";

interface DashboardLayoutProps {
  activePage: PageId;
  onSelectPage: (page: PageId) => void;
  title: string;
  subtitle?: string;
  lastScanIso?: string | null;
  scanning: boolean;
  onAnalyse: () => void;
  error?: string | null;
  scanMessage?: string | null;
  children: ReactNode;
}

export function DashboardLayout({
  activePage,
  onSelectPage,
  title,
  subtitle,
  lastScanIso,
  scanning,
  onAnalyse,
  error,
  scanMessage,
  children,
}: DashboardLayoutProps) {
  return (
    <div className="flex min-h-screen bg-surface-bg">
      <Sidebar activePage={activePage} onSelectPage={onSelectPage} />
      <main className="flex-1 min-w-0 px-6 lg:px-8 py-5 max-w-[1440px]">
        <Header
          title={title}
          subtitle={subtitle}
          lastScanIso={lastScanIso}
          scanning={scanning}
          onAnalyse={onAnalyse}
        />

        {error && (
          <div className="mb-4 flex items-center gap-2.5 px-4 py-3 rounded-xl bg-[#fdecec] border border-[#f5c7c4] text-[#912018] text-sm">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        {scanMessage && !error && (
          <div className="mb-4 flex items-center gap-2.5 px-4 py-2.5 rounded-xl bg-brand-soft border border-brand-border text-brand text-sm font-medium">
            <CheckCircle2 className="w-4 h-4 shrink-0" />
            <span>{scanMessage}</span>
          </div>
        )}

        <div className="space-y-4">{children}</div>
      </main>
    </div>
  );
}
