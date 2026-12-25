import { useMemo, useState } from "react";
import { ArrowUpDown, Cpu, MemoryStick, Search, ShieldCheck } from "lucide-react";
import { Badge, type BadgeTone } from "../components/Badge";
import { EmptyState } from "../components/EmptyState";
import { ProgressBar } from "../components/ProgressBar";
import { StatusStrip } from "../components/StatusStrip";
import type { AdvisorScanPayload, ApplicationItem } from "../types/api";
import { formatMemoryMb } from "../utils/format";

interface ApplicationsPageProps {
  scan: AdvisorScanPayload | null;
}

type AppFilter = "all" | "foreground" | "background";
type SortKey = "name" | "cpu" | "memory" | "impact";

const IMPACT_ORDER: Record<string, number> = {
  high: 3,
  moderate: 2,
  low: 1,
  minimal: 0,
};

export function ApplicationsPage({ scan }: ApplicationsPageProps) {
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState<AppFilter>("all");
  const [sortKey, setSortKey] = useState<SortKey>("cpu");
  const [sortAsc, setSortAsc] = useState(false);

  const snap = scan?.snapshot_summary;
  const allApps: ApplicationItem[] = scan?.application_analysis?.top_applications ?? [];

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    const list = allApps.filter((app) => {
      if (q && !app.name.toLowerCase().includes(q)) return false;
      if (filter === "foreground" && app.is_background !== false) return false;
      if (filter === "background" && app.is_background !== true) return false;
      return true;
    });
    const dir = sortAsc ? 1 : -1;
    return [...list].sort((a, b) => {
      if (sortKey === "name") return a.name.localeCompare(b.name) * dir;
      if (sortKey === "memory") return (a.memory_rss_mb - b.memory_rss_mb) * dir;
      if (sortKey === "impact") {
        return ((IMPACT_ORDER[a.impact_level] ?? 0) - (IMPACT_ORDER[b.impact_level] ?? 0)) * dir;
      }
      return ((a.cpu_percent_sum ?? -1) - (b.cpu_percent_sum ?? -1)) * dir;
    });
  }, [allApps, search, filter, sortKey, sortAsc]);

  const toggleSort = (key: SortKey) => {
    if (sortKey === key) setSortAsc((prev) => !prev);
    else {
      setSortKey(key);
      setSortAsc(key === "name");
    }
  };

  const impactBadge = (app: ApplicationItem): { tone: BadgeTone; label: string } => {
    if (app.is_protected) return { tone: "blue", label: "Protected" };
    if (app.impact_level === "high") return { tone: "red", label: "High" };
    if (app.impact_level === "moderate") return { tone: "amber", label: "Medium" };
    if (app.impact_level === "low") return { tone: "emerald", label: "Low" };
    return { tone: "slate", label: "Minimal" };
  };

  return (
    <>
      <StatusStrip scan={scan} showCapacityRow />

      {/* Row 2: CPU + Memory Utilization */}
      <section className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div className="bs-card p-5">
          <div className="flex items-center justify-between mb-3">
            <div className="flex items-center gap-2.5">
              <div className="w-8 h-8 rounded-lg bg-brand-soft text-brand flex items-center justify-center">
                <Cpu className="w-4 h-4" />
              </div>
              <span className="text-sm font-bold text-ink-primary">CPU Usage</span>
            </div>
            <span className="text-lg font-bold text-ink-primary">
              {snap?.cpu_percent !== null && snap?.cpu_percent !== undefined
                ? `${Math.round(snap.cpu_percent)}%`
                : "N/A"}
            </span>
          </div>
          <ProgressBar value={snap?.cpu_percent} />
        </div>

        <div className="bs-card p-5">
          <div className="flex items-center justify-between mb-3">
            <div className="flex items-center gap-2.5">
              <div className="w-8 h-8 rounded-lg bg-brand-soft text-brand flex items-center justify-center">
                <MemoryStick className="w-4 h-4" />
              </div>
              <span className="text-sm font-bold text-ink-primary">Memory Usage</span>
            </div>
            <span className="text-lg font-bold text-ink-primary">
              {snap?.memory_percent !== null && snap?.memory_percent !== undefined
                ? `${Math.round(snap.memory_percent)}%`
                : "N/A"}
            </span>
          </div>
          <ProgressBar value={snap?.memory_percent} />
        </div>
      </section>

      {/* Row 3: Searchable, Filterable, Sortable Table */}
      <section className="bs-card p-5">
        <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
          <div className="relative flex-1 min-w-[220px]">
            <Search className="w-4 h-4 text-ink-muted absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search applications..."
              className="w-full pl-9 pr-3 py-2 text-sm border border-surface-border rounded-xl outline-none focus:border-brand bg-white"
            />
          </div>

          <div className="inline-flex items-center gap-1.5 bg-surface-bg p-1 rounded-xl border border-surface-border">
            {(
              [
                { id: "all", label: "All" },
                { id: "foreground", label: "Foreground" },
                { id: "background", label: "Background" },
              ] as const
            ).map((btn) => (
              <button
                key={btn.id}
                type="button"
                onClick={() => setFilter(btn.id)}
                className={`px-3.5 py-1.5 rounded-lg text-xs font-semibold transition-colors ${
                  filter === btn.id
                    ? "bg-brand text-white shadow-sm"
                    : "text-ink-primary hover:bg-white"
                }`}
              >
                {btn.label}
              </button>
            ))}
          </div>
        </div>

        {filtered.length > 0 ? (
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead>
                <tr>
                  <th className="bs-table-th">
                    <button type="button" onClick={() => toggleSort("name")} className="inline-flex items-center gap-1">
                      Application <ArrowUpDown className="w-3 h-3" />
                    </button>
                  </th>
                  <th className="bs-table-th">
                    <button type="button" onClick={() => toggleSort("cpu")} className="inline-flex items-center gap-1">
                      CPU usage <ArrowUpDown className="w-3 h-3" />
                    </button>
                  </th>
                  <th className="bs-table-th">
                    <button type="button" onClick={() => toggleSort("memory")} className="inline-flex items-center gap-1">
                      Memory <ArrowUpDown className="w-3 h-3" />
                    </button>
                  </th>
                  <th className="bs-table-th">
                    <button type="button" onClick={() => toggleSort("impact")} className="inline-flex items-center gap-1">
                      Estimated impact <ArrowUpDown className="w-3 h-3" />
                    </button>
                  </th>
                  <th className="bs-table-th">Suggested action</th>
                </tr>
              </thead>
              <tbody>
                {filtered.map((app) => {
                  const badge = impactBadge(app);
                  return (
                    <tr key={app.name}>
                      <td className="bs-table-td font-semibold">
                        <div className="flex items-center gap-2">
                          {app.is_protected && <ShieldCheck className="w-4 h-4 text-[#175cd3] shrink-0" />}
                          <span>{app.name}</span>
                        </div>
                      </td>
                      <td className="bs-table-td">
                        {app.cpu_percent_sum !== null && app.cpu_percent_sum !== undefined
                          ? app.cpu_percent_sum < 1 && app.cpu_percent_sum > 0
                            ? "< 1%"
                            : `${app.cpu_percent_sum.toFixed(1)}%`
                          : "N/A"}
                      </td>
                      <td className="bs-table-td">{formatMemoryMb(app.memory_rss_mb)}</td>
                      <td className="bs-table-td">
                        <Badge tone={badge.tone}>{badge.label}</Badge>
                      </td>
                      <td className="bs-table-td">
                        <span className="inline-block px-3 py-1 rounded-lg bg-brand-soft/60 text-ink-primary text-xs font-medium">
                          {app.suggested_action ?? "Keep running"}
                        </span>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <EmptyState
            title={scan ? "No matching applications" : "No application data yet"}
            description={
              scan
                ? "Try clearing your search term or switching the Foreground/Background filter."
                : "Click 'Analyse My Battery' to inspect live running applications."
            }
          />
        )}
      </section>

      <p className="text-xs italic text-ink-muted px-1">
        Impact estimated from resource usage; not directly measured energy.
      </p>
    </>
  );
}
