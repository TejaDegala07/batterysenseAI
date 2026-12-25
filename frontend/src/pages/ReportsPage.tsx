import { useEffect, useState } from "react";
import { BatteryCharging, Download, FileText, Loader2 } from "lucide-react";
import { fetchReports, generatePdfReport, reportDownloadUrl } from "../api/client";
import { EmptyState } from "../components/EmptyState";
import { StatusStrip } from "../components/StatusStrip";
import type { AdvisorScanPayload, ReportHistoryItem } from "../types/api";
import { formatPercent, runtimeSourceLabel } from "../utils/format";

interface ReportsPageProps {
  scan: AdvisorScanPayload | null;
}

const SECTION_OPTIONS = [
  { id: "health", label: "Battery health (capacity, wear, charge cycles)" },
  { id: "runtime", label: "Runtime (estimated and actual)" },
  { id: "apps", label: "App usage (resource activity by application)" },
  { id: "recommendations", label: "Recommendations (AI-powered optimization tips)" },
  { id: "alerts", label: "Alerts (notable battery events)" },
];

export function ReportsPage({ scan }: ReportsPageProps) {
  const today = new Date().toISOString().slice(0, 10);
  const thirtyAgo = new Date(Date.now() - 30 * 86400 * 1000).toISOString().slice(0, 10);

  const [startDate, setStartDate] = useState(thirtyAgo);
  const [endDate, setEndDate] = useState(today);
  const [sections, setSections] = useState<Set<string>>(
    new Set(SECTION_OPTIONS.map((s) => s.id))
  );
  const [reports, setReports] = useState<ReportHistoryItem[]>([]);
  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    void fetchReports()
      .then((res) => setReports(res.reports))
      .catch(() => {});
  }, []);

  const toggleSection = (id: string) => {
    setSections((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const handleGenerate = async () => {
    setGenerating(true);
    setError(null);
    try {
      const res = await generatePdfReport({
        start_date: startDate || null,
        end_date: endDate || null,
        sections: Array.from(sections),
      });
      setReports(res.reports);
      // Trigger direct browser download of the generated PDF.
      const link = document.createElement("a");
      link.href = reportDownloadUrl(res.report.filename);
      link.download = res.report.filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to generate PDF report.");
    } finally {
      setGenerating(false);
    }
  };

  const snap = scan?.snapshot_summary;
  const health = scan?.battery_health?.current_health;
  const runtime = scan?.runtime_prediction;
  const topRec = scan?.recommendations?.recommendations?.[0];

  return (
    <>
      <StatusStrip scan={scan} showCapacityRow />

      <section className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* Left: Generate Report */}
        <div className="bs-card p-6 lg:col-span-5 space-y-5">
          <div>
            <h2 className="text-[20px] font-bold text-ink-primary">Generate Report</h2>
            <p className="text-xs text-ink-secondary mt-0.5">
              Create a battery analysis PDF report for a selected time period.
            </p>
          </div>

          <div className="space-y-1.5">
            <p className="text-sm font-semibold text-ink-primary">Date Range</p>
            <div className="flex items-center gap-2">
              <input
                type="date"
                value={startDate}
                onChange={(e) => setStartDate(e.target.value)}
                className="flex-1 bg-white border border-surface-border rounded-xl px-3 py-2 text-xs font-medium outline-none focus:border-brand"
              />
              <span className="text-xs text-ink-secondary">to</span>
              <input
                type="date"
                value={endDate}
                onChange={(e) => setEndDate(e.target.value)}
                className="flex-1 bg-white border border-surface-border rounded-xl px-3 py-2 text-xs font-medium outline-none focus:border-brand"
              />
            </div>
          </div>

          <div className="space-y-2">
            <p className="text-sm font-semibold text-ink-primary">Include Sections</p>
            {SECTION_OPTIONS.map((opt) => (
              <label key={opt.id} className="flex items-center gap-2.5 text-xs text-ink-primary cursor-pointer">
                <input
                  type="checkbox"
                  checked={sections.has(opt.id)}
                  onChange={() => toggleSection(opt.id)}
                  className="accent-brand w-4 h-4 rounded"
                />
                <span>{opt.label}</span>
              </label>
            ))}
          </div>

          {error && <p className="text-xs text-[#b42318]">{error}</p>}

          <button
            type="button"
            onClick={() => void handleGenerate()}
            disabled={generating || sections.size === 0}
            className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-brand hover:bg-brand-hover disabled:opacity-60 text-white text-sm font-semibold"
          >
            {generating ? (
              <Loader2 className="w-4 h-4 animate-spin" />
            ) : (
              <FileText className="w-4 h-4" />
            )}
            Generate PDF report
          </button>
        </div>

        {/* Right: Report Preview (A4) */}
        <div className="bs-card p-6 lg:col-span-7">
          <h2 className="text-[18px] font-bold text-ink-primary mb-3">Report Preview (A4)</h2>
          <div className="border border-surface-border rounded-xl p-5 bg-surface-bg/30 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-surface-border">
              <div className="flex items-center gap-2.5">
                <div className="w-8 h-8 rounded-lg bg-brand-soft text-brand flex items-center justify-center">
                  <BatteryCharging className="w-5 h-5" />
                </div>
                <div>
                  <p className="text-sm font-bold text-ink-primary">BatterySense AI</p>
                  <p className="text-[11px] text-ink-secondary">Battery Summary Report</p>
                </div>
              </div>
              <p className="text-xs text-ink-secondary">
                Period: {startDate} – {endDate}
              </p>
            </div>

            <div>
              <p className="text-xs font-bold text-ink-primary mb-2">Battery Summary</p>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div className="p-3.5 rounded-xl bg-white border border-surface-border">
                  <p className="text-[11px] text-ink-secondary">Battery Health</p>
                  <p className="text-xl font-bold text-brand mt-0.5">
                    {formatPercent(health?.health_percent)}
                  </p>
                  <p className="text-[10px] text-ink-muted mt-0.5">{health?.source ?? "unavailable"}</p>
                </div>
                <div className="p-3.5 rounded-xl bg-white border border-surface-border">
                  <p className="text-[11px] text-ink-secondary">Charge Level</p>
                  <p className="text-xl font-bold text-brand mt-0.5">
                    {formatPercent(snap?.battery_percent)}
                  </p>
                  <p className="text-[10px] text-ink-muted mt-0.5">measured</p>
                </div>
                <div className="p-3.5 rounded-xl bg-white border border-surface-border">
                  <p className="text-[11px] text-ink-secondary">Estimated Runtime</p>
                  <p className="text-xl font-bold text-brand mt-0.5">
                    {runtime?.formatted ?? (snap?.plugged ? "On AC" : "N/A")}
                  </p>
                  <p className="text-[10px] text-ink-muted mt-0.5">
                    {runtimeSourceLabel(runtime?.source, runtime?.is_provisional)}
                  </p>
                </div>
              </div>
            </div>

            <div>
              <p className="text-xs font-bold text-ink-primary mb-1.5">Top Recommendation</p>
              <div className="p-3 rounded-xl bg-brand-soft/60 border border-brand-border text-xs text-ink-primary">
                {topRec
                  ? `${topRec.title} — ${topRec.suggested_action}`
                  : "No active recommendations for the current scan. Run 'Analyse My Battery' to populate."}
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Bottom: Report History */}
      <section className="bs-card p-5">
        <h2 className="text-[17px] font-bold text-ink-primary mb-1">Report History</h2>
        <p className="text-xs text-ink-secondary mb-3">Previously generated reports are listed here.</p>

        {reports.length > 0 ? (
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead>
                <tr>
                  <th className="bs-table-th">Report</th>
                  <th className="bs-table-th">Period</th>
                  <th className="bs-table-th">Size</th>
                  <th className="bs-table-th text-right">Download</th>
                </tr>
              </thead>
              <tbody>
                {reports.map((rep) => (
                  <tr key={rep.id}>
                    <td className="bs-table-td font-semibold">{rep.filename}</td>
                    <td className="bs-table-td text-xs text-ink-secondary">
                      {rep.start_date || "All"} to {rep.end_date || "All"}
                    </td>
                    <td className="bs-table-td text-xs text-ink-secondary">
                      {(rep.size_bytes / 1024).toFixed(1)} KB
                    </td>
                    <td className="bs-table-td text-right">
                      <a
                        href={reportDownloadUrl(rep.filename)}
                        download={rep.filename}
                        className="inline-flex items-center gap-1.5 px-3 py-1 rounded-lg border border-brand text-brand text-xs font-semibold hover:bg-brand-soft"
                      >
                        <Download className="w-3.5 h-3.5" />
                        Download PDF
                      </a>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <EmptyState
            title="No reports yet"
            description="Generate your first report using the form above."
          />
        )}
      </section>
    </>
  );
}
