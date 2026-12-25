import { useMemo, useState } from "react";
import { Clock, Heart, Monitor, Power, Sparkles } from "lucide-react";
import { Badge, type BadgeTone } from "../components/Badge";
import { EmptyState } from "../components/EmptyState";
import { StatusStrip } from "../components/StatusStrip";
import type { AdvisorScanPayload, RecommendationItem } from "../types/api";

interface RecommendationsPageProps {
  scan: AdvisorScanPayload | null;
}

const PRIORITY_RANK: Record<string, number> = { high: 3, medium: 2, low: 1 };
const IMPACT_RANK: Record<string, number> = { high: 3, moderate: 2, low: 1 };

const HEALTH_CATEGORIES = new Set(["charging_habits", "battery_degradation", "startup_application"]);

function isHealthCategory(category: string): boolean {
  return HEALTH_CATEGORIES.has(category);
}

function priorityTone(priority: string): BadgeTone {
  if (priority === "high") return "red";
  if (priority === "medium") return "amber";
  return "slate";
}

function RecommendationCard({ rec }: { rec: RecommendationItem }) {
  const Icon =
    rec.category === "screen_brightness"
      ? Monitor
      : rec.category === "startup_application"
      ? Power
      : rec.category === "battery_degradation" || rec.category === "charging_habits"
      ? Heart
      : Sparkles;

  return (
    <article className="bs-card p-5">
      <div className="flex flex-col md:flex-row md:items-start gap-4">
        <div className="w-11 h-11 rounded-xl bg-brand-soft text-brand flex items-center justify-center shrink-0">
          <Icon className="w-5 h-5" />
        </div>

        <div className="flex-1 min-w-0">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2.5">
              <h3 className="text-[16px] font-bold text-ink-primary">{rec.title}</h3>
              <Badge tone={priorityTone(rec.priority)}>
                {rec.priority.charAt(0).toUpperCase() + rec.priority.slice(1)} Priority
              </Badge>
            </div>
            <Badge tone="emerald">
              Confidence: {rec.confidence.charAt(0).toUpperCase() + rec.confidence.slice(1)}
            </Badge>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-4 mt-3.5 text-xs leading-relaxed">
            <div>
              <p className="font-semibold text-ink-primary mb-0.5">Measurement / Evidence:</p>
              <p className="text-ink-secondary">
                {rec.evidence_source?.replace(/_/g, " ") ?? "Telemetry reading"}
                {rec.estimated_battery_impact ? ` · Impact: ${rec.estimated_battery_impact}` : ""}
              </p>
            </div>
            <div>
              <p className="font-semibold text-ink-primary mb-0.5">Explanation:</p>
              <p className="text-ink-secondary">{rec.reason}</p>
            </div>
            <div>
              <p className="font-semibold text-ink-primary mb-0.5">Suggested Action:</p>
              <p className="text-ink-secondary">{rec.suggested_action}</p>
            </div>
          </div>
        </div>
      </div>
    </article>
  );
}

export function RecommendationsPage({ scan }: RecommendationsPageProps) {
  const [sortBy, setSortBy] = useState<"priority_desc" | "priority_asc" | "impact">("priority_desc");
  const [category, setCategory] = useState<string>("all");

  const allRecs = scan?.recommendations?.recommendations ?? [];

  const categories = useMemo(() => {
    const unique = Array.from(new Set(allRecs.map((r) => r.category)));
    return unique.sort();
  }, [allRecs]);

  const filteredSorted = useMemo(() => {
    const list = category === "all" ? allRecs : allRecs.filter((r) => r.category === category);
    return [...list].sort((a, b) => {
      if (sortBy === "priority_asc") {
        return (PRIORITY_RANK[a.priority] ?? 0) - (PRIORITY_RANK[b.priority] ?? 0);
      }
      if (sortBy === "impact") {
        return (
          (IMPACT_RANK[b.estimated_battery_impact] ?? 0) -
          (IMPACT_RANK[a.estimated_battery_impact] ?? 0)
        );
      }
      return (PRIORITY_RANK[b.priority] ?? 0) - (PRIORITY_RANK[a.priority] ?? 0);
    });
  }, [allRecs, category, sortBy]);

  const runtimeRecs = filteredSorted.filter((r) => !isHealthCategory(r.category));
  const healthRecs = filteredSorted.filter((r) => isHealthCategory(r.category));

  return (
    <>
      <StatusStrip scan={scan} showCapacityRow />

      {/* Controls Bar */}
      <section className="flex flex-wrap items-center gap-4">
        <div className="flex items-center gap-2 text-sm">
          <label htmlFor="rec-sort" className="text-ink-secondary font-medium">
            Sort by:
          </label>
          <select
            id="rec-sort"
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value as typeof sortBy)}
            className="bg-white border border-surface-border rounded-xl px-3 py-2 text-sm font-medium text-ink-primary outline-none focus:border-brand"
          >
            <option value="priority_desc">Priority (High → Low)</option>
            <option value="priority_asc">Priority (Low → High)</option>
            <option value="impact">Estimated Impact</option>
          </select>
        </div>

        <div className="flex items-center gap-2 text-sm">
          <label htmlFor="rec-cat" className="text-ink-secondary font-medium">
            Category:
          </label>
          <select
            id="rec-cat"
            value={category}
            onChange={(e) => setCategory(e.target.value)}
            className="bg-white border border-surface-border rounded-xl px-3 py-2 text-sm font-medium text-ink-primary outline-none focus:border-brand"
          >
            <option value="all">All Categories</option>
            {categories.map((cat) => (
              <option key={cat} value={cat}>
                {cat.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase())}
              </option>
            ))}
          </select>
        </div>
      </section>

      {!scan ? (
        <EmptyState
          title="No scan data yet"
          description="Click 'Analyse My Battery' to generate personalized, evidence-based recommendations."
        />
      ) : (
        <>
          {/* Runtime Savings Section */}
          <section className="space-y-3">
            <div className="flex items-center gap-2.5 px-4 py-2.5 rounded-xl bg-brand-soft border border-brand-border">
              <Clock className="w-4 h-4 text-brand shrink-0" />
              <span className="text-sm font-bold text-ink-primary">Runtime Savings</span>
              <span className="text-xs text-ink-secondary hidden sm:inline">
                | Recommendations to reduce power usage and extend your runtime.
              </span>
            </div>
            {runtimeRecs.length > 0 ? (
              <div className="space-y-3">
                {runtimeRecs.map((rec) => (
                  <RecommendationCard key={rec.id} rec={rec} />
                ))}
              </div>
            ) : (
              <EmptyState
                title="No runtime recommendations active"
                description="No immediate runtime-saving issues matched the current filter."
              />
            )}
          </section>

          {/* Battery Health Section */}
          <section className="space-y-3">
            <div className="flex items-center gap-2.5 px-4 py-2.5 rounded-xl bg-brand-soft border border-brand-border">
              <Heart className="w-4 h-4 text-brand shrink-0" />
              <span className="text-sm font-bold text-ink-primary">Battery Health</span>
              <span className="text-xs text-ink-secondary hidden sm:inline">
                | Recommendations to reduce battery wear and help maintain long-term capacity.
              </span>
            </div>
            {healthRecs.length > 0 ? (
              <div className="space-y-3">
                {healthRecs.map((rec) => (
                  <RecommendationCard key={rec.id} rec={rec} />
                ))}
              </div>
            ) : (
              <EmptyState
                title="No long-term battery health recommendations active"
                description="No charging-habit, startup, or wear alerts matched the current filter."
              />
            )}
          </section>
        </>
      )}
    </>
  );
}
