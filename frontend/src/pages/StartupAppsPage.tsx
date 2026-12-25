import { Info, LayoutGrid, Search, ShieldCheck } from "lucide-react";
import { Badge, type BadgeTone } from "../components/Badge";
import { EmptyState } from "../components/EmptyState";
import { StatusStrip } from "../components/StatusStrip";
import type { AdvisorScanPayload } from "../types/api";

interface StartupAppsPageProps {
  scan: AdvisorScanPayload | null;
}

export function StartupAppsPage({ scan }: StartupAppsPageProps) {
  const startup = scan?.startup_analysis;
  const entries = startup?.entries ?? [];

  const actionTone = (action?: string): BadgeTone => {
    if (action === "Keep enabled") return "emerald";
    if (action === "Review") return "amber";
    if (action === "User preference") return "blue";
    return "slate";
  };

  return (
    <>
      <StatusStrip scan={scan} showCapacityRow />

      {/* Row 2: 3 Summary KPI Cards */}
      <section className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <div className="bs-card p-5 flex items-center gap-4">
          <div className="w-11 h-11 rounded-xl bg-brand-soft text-brand flex items-center justify-center shrink-0">
            <LayoutGrid className="w-5 h-5" />
          </div>
          <div>
            <p className="text-2xl font-bold text-ink-primary">{startup?.enabled_count ?? 0}</p>
            <p className="text-xs text-ink-secondary">Enabled startup apps</p>
          </div>
        </div>

        <div className="bs-card p-5 flex items-center gap-4">
          <div className="w-11 h-11 rounded-xl bg-[#fef5e4] text-[#9b6100] flex items-center justify-center shrink-0">
            <Search className="w-5 h-5" />
          </div>
          <div>
            <p className="text-2xl font-bold text-ink-primary">
              {startup?.review_candidates_count ?? 0}
            </p>
            <p className="text-xs text-ink-secondary">Review candidates</p>
          </div>
        </div>

        <div className="bs-card p-5 flex items-center gap-4">
          <div className="w-11 h-11 rounded-xl bg-brand-soft text-brand flex items-center justify-center shrink-0">
            <ShieldCheck className="w-5 h-5" />
          </div>
          <div>
            <p className="text-2xl font-bold text-ink-primary">
              {startup?.protected_count ?? 0}
            </p>
            <p className="text-xs text-ink-secondary">Protected entries</p>
          </div>
        </div>
      </section>

      {/* Row 3: Startup Applications Table + Info Guide */}
      <section className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="bs-card p-5 lg:col-span-8">
          <div className="mb-3">
            <h2 className="text-[17px] font-bold text-ink-primary">Startup Applications</h2>
            <p className="text-xs text-ink-secondary mt-0.5">
              Apps discovered in Windows Run keys and Startup folders (read-only)
            </p>
          </div>

          {entries.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead>
                  <tr>
                    <th className="bs-table-th">App</th>
                    <th className="bs-table-th">Startup Status</th>
                    <th className="bs-table-th">Category</th>
                    <th className="bs-table-th">Recommended Action</th>
                  </tr>
                </thead>
                <tbody>
                  {entries.map((entry) => (
                    <tr key={`${entry.name}-${entry.source}`}>
                      <td className="bs-table-td font-semibold">{entry.name}</td>
                      <td className="bs-table-td">
                        <Badge
                          tone={
                            entry.enabled === true
                              ? "emerald"
                              : entry.enabled === false
                              ? "slate"
                              : "amber"
                          }
                        >
                          {entry.enabled === true
                            ? "Enabled"
                            : entry.enabled === false
                            ? "Disabled"
                            : "Unknown"}
                        </Badge>
                      </td>
                      <td className="bs-table-td text-ink-secondary">
                        {entry.category_label ?? "Application"}
                      </td>
                      <td className="bs-table-td">
                        <Badge tone={actionTone(entry.recommended_action)}>
                          {entry.recommended_action ?? "Review"}
                        </Badge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <EmptyState
              title="No startup entries collected"
              description="Click 'Analyse My Battery' to inspect Windows startup entries safely in read-only mode."
            />
          )}
        </div>

        <div className="bs-card p-5 lg:col-span-4">
          <div className="rounded-xl bg-brand-soft/60 border border-brand-border p-4">
            <div className="flex items-center gap-2 text-ink-primary font-bold text-sm mb-2">
              <Info className="w-4 h-4 text-brand shrink-0" />
              <span>How to review startup apps</span>
            </div>
            <p className="text-xs text-ink-secondary leading-relaxed">
              Open Task Manager to review and manage startup apps. In Windows, press{" "}
              <strong className="text-ink-primary">Ctrl + Shift + Esc</strong> to open Task
              Manager, then go to the <strong className="text-ink-primary">Startup apps</strong>{" "}
              tab. There you can see which apps start with Windows and choose to disable the ones
              you don&apos;t need.
            </p>
            <p className="text-[11px] text-ink-muted mt-3">
              BatterySense AI never disables startup programs automatically.
            </p>
          </div>
        </div>
      </section>
    </>
  );
}
