import { useEffect, useState } from "react";
import { ArrowRight, Clock, Info, Loader2 } from "lucide-react";
import { runWhatIfSimulation } from "../api/client";
import { EmptyState } from "../components/EmptyState";
import { StatusStrip } from "../components/StatusStrip";
import type { AdvisorScanPayload, WhatIfResult } from "../types/api";

interface WhatIfPageProps {
  scan: AdvisorScanPayload | null;
}

export function WhatIfPage({ scan }: WhatIfPageProps) {
  const snap = scan?.snapshot_summary;
  const currentBrightness = snap?.screen_brightness_percent ?? null;
  const currentPowerMode = snap?.power_mode ?? "Balanced";

  const [proposedBrightness, setProposedBrightness] = useState<number>(
    currentBrightness !== null ? Math.max(20, currentBrightness - 20) : 60
  );
  const [powerMode, setPowerMode] = useState<string>(currentPowerMode);
  const [includeApps, setIncludeApps] = useState<boolean>(true);
  const [loading, setLoading] = useState<boolean>(false);
  const [result, setResult] = useState<WhatIfResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (currentBrightness !== null) {
      setProposedBrightness(Math.max(20, currentBrightness - 20));
    }
    if (snap?.power_mode) {
      setPowerMode(snap.power_mode);
    }
  }, [currentBrightness, snap?.power_mode]);

  const handleEstimate = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await runWhatIfSimulation({
        target_brightness_percent: currentBrightness !== null ? proposedBrightness : null,
        target_power_mode: powerMode,
        include_running_apps: includeApps,
      });
      setResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "What-if simulation failed.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <>
      <StatusStrip scan={scan} showCapacityRow />

      <section className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* Left: Configure Scenario */}
        <div className="bs-card p-6 lg:col-span-6 space-y-5">
          <div>
            <h2 className="text-[20px] font-bold text-ink-primary">Configure Scenario</h2>
            <p className="text-xs text-ink-secondary mt-0.5">
              Estimate how changes could affect your battery runtime.
            </p>
          </div>

          <div className="space-y-3">
            <p className="text-sm font-semibold text-ink-primary">Display brightness</p>
            <div className="flex items-center gap-3 text-sm">
              <span className="w-16 text-ink-secondary">Current</span>
              <span className="w-12 font-semibold text-ink-primary">
                {currentBrightness !== null ? `${currentBrightness}%` : "N/A"}
              </span>
              <input
                type="range"
                min={0}
                max={100}
                value={currentBrightness ?? 0}
                disabled
                className="flex-1 accent-brand opacity-60"
              />
            </div>
            <div className="flex items-center gap-3 text-sm">
              <span className="w-16 text-ink-secondary">Proposed</span>
              <span className="w-12 font-semibold text-ink-primary">{proposedBrightness}%</span>
              <input
                type="range"
                min={10}
                max={100}
                value={proposedBrightness}
                onChange={(e) => setProposedBrightness(Number(e.target.value))}
                disabled={currentBrightness === null}
                className="flex-1 accent-brand"
              />
            </div>
          </div>

          <div className="space-y-1.5">
            <label htmlFor="whatif-mode" className="text-sm font-semibold text-ink-primary block">
              Power mode
            </label>
            <select
              id="whatif-mode"
              value={powerMode}
              onChange={(e) => setPowerMode(e.target.value)}
              className="w-full bg-white border border-surface-border rounded-xl px-3.5 py-2.5 text-sm font-medium text-ink-primary outline-none focus:border-brand"
            >
              <option value="Power saver">Power saver</option>
              <option value="Balanced">Balanced</option>
              <option value="High performance">High performance</option>
            </select>
          </div>

          <div className="space-y-1.5">
            <p className="text-sm font-semibold text-ink-primary">Review application impact</p>
            <label className="flex items-start gap-2.5 text-sm cursor-pointer">
              <input
                type="checkbox"
                checked={includeApps}
                onChange={(e) => setIncludeApps(e.target.checked)}
                className="mt-1 accent-brand w-4 h-4 rounded"
              />
              <span>
                <span className="font-medium text-ink-primary block">
                  Include currently running applications
                </span>
                <span className="text-xs text-ink-secondary">
                  Uncheck to estimate potential gain from closing non-essential active apps.
                </span>
              </span>
            </label>
          </div>

          <button
            type="button"
            onClick={handleEstimate}
            disabled={loading || !scan}
            className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-brand hover:bg-brand-hover disabled:opacity-60 text-white text-sm font-semibold transition-colors"
          >
            {loading && <Loader2 className="w-4 h-4 animate-spin" />}
            Estimate runtime
          </button>

          {error && <p className="text-xs text-[#b42318]">{error}</p>}

          <div className="flex items-start gap-2.5 p-3.5 rounded-xl bg-surface-bg border border-surface-border text-xs text-ink-secondary">
            <Info className="w-4 h-4 text-ink-secondary shrink-0 mt-0.5" />
            <span>
              <strong className="text-ink-primary">This is a what-if scenario.</strong> It
              estimates potential runtime and does not change your actual system settings
              (brightness, power mode, or running apps).
            </span>
          </div>
        </div>

        {/* Right: Estimated Result */}
        <div className="bs-card p-6 lg:col-span-6 flex flex-col justify-between gap-4">
          <div>
            <h2 className="text-[20px] font-bold text-ink-primary">Estimated Result</h2>
            <p className="text-xs text-ink-secondary mt-0.5">
              Comparison between your current state and the configured scenario.
            </p>
          </div>

          {result?.status === "ready" ? (
            <div className="space-y-4 my-auto">
              <div className="flex items-center justify-center gap-4">
                <div className="flex-1 p-5 rounded-2xl bg-surface-bg border border-surface-border text-center">
                  <p className="text-xs text-ink-secondary mb-1">Current estimate</p>
                  <p className="text-3xl font-bold text-ink-primary">
                    {result.baseline_formatted ?? "N/A"}
                  </p>
                </div>
                <ArrowRight className="w-5 h-5 text-ink-muted shrink-0" />
                <div className="flex-1 p-5 rounded-2xl bg-brand-soft/50 border border-brand-border text-center">
                  <p className="text-xs text-ink-secondary mb-1">Scenario estimate</p>
                  <p className="text-3xl font-bold text-brand">
                    {result.estimated_formatted ?? "N/A"}
                  </p>
                </div>
              </div>

              <div className="flex items-center gap-3 p-4 rounded-xl bg-brand-soft border border-brand-border">
                <Clock className="w-6 h-6 text-brand shrink-0" />
                <div>
                  <p className="text-xs text-ink-secondary">Potential gain</p>
                  <p className="text-2xl font-bold text-brand">
                    {result.delta_minutes !== undefined
                      ? `${result.delta_minutes >= 0 ? "+" : ""}${result.delta_minutes.toFixed(1)} min`
                      : "N/A"}
                  </p>
                </div>
              </div>

              <div className="flex items-start gap-2 p-3 rounded-xl bg-surface-bg border border-surface-border text-xs text-ink-secondary">
                <Info className="w-4 h-4 shrink-0 mt-0.5" />
                <span>
                  {result.source.replace(/_/g, " ")} · confidence: {result.confidence}.{" "}
                  {result.note}
                </span>
              </div>
            </div>
          ) : (
            <EmptyState
              title={
                result?.status === "not_applicable"
                  ? "Device is plugged in"
                  : result?.status === "insufficient_data"
                  ? "Baseline unavailable"
                  : "Run a scenario"
              }
              description={
                result?.reason ??
                "Configure a hypothetical brightness, power mode, or app change and click 'Estimate runtime'."
              }
              className="my-auto"
            />
          )}
        </div>
      </section>
    </>
  );
}
