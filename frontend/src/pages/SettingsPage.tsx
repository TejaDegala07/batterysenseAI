import { useEffect, useState } from "react";
import { Activity, BarChart3, Bell, CheckCircle2, Database, Download, Loader2, Shield } from "lucide-react";
import { csvExportUrl, fetchSettings, saveSettings } from "../api/client";
import { StatusStrip } from "../components/StatusStrip";
import type { AdvisorScanPayload, UISettings } from "../types/api";

interface SettingsPageProps {
  scan: AdvisorScanPayload | null;
  settings: UISettings | null;
  onSettingsSaved: (next: UISettings) => void;
}

const DEFAULT_SETTINGS: UISettings = {
  sampling_interval_seconds: 30,
  background_monitoring: false,
  discharge_endpoint_percent: 5,
  auto_retrain: true,
  retention_days: 90,
  notify_low_battery: true,
  notify_high_discharge: true,
  notify_health_change: false,
};

function Toggle({ checked, onChange, label }: { checked: boolean; onChange: (val: boolean) => void; label: string }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      onClick={() => onChange(!checked)}
      className={`w-11 h-6 rounded-full transition-colors p-0.5 shrink-0 ${
        checked ? "bg-brand" : "bg-[#cbd5d6]"
      }`}
    >
      <span
        className={`block w-5 h-5 rounded-full bg-white shadow transition-transform ${
          checked ? "translate-x-5" : "translate-x-0"
        }`}
      />
    </button>
  );
}

export function SettingsPage({ scan, settings, onSettingsSaved }: SettingsPageProps) {
  const [form, setForm] = useState<UISettings>(settings ?? DEFAULT_SETTINGS);
  const [saving, setSaving] = useState(false);
  const [savedMsg, setSavedMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (settings) setForm(settings);
    else {
      void fetchSettings()
        .then((res) => setForm(res.settings))
        .catch(() => {});
    }
  }, [settings]);

  const handleSave = async () => {
    setSaving(true);
    setSavedMsg(null);
    setError(null);
    try {
      const res = await saveSettings(form);
      setForm(res.settings);
      onSettingsSaved(res.settings);
      setSavedMsg("Settings saved and applied locally.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save settings.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <>
      <StatusStrip scan={scan} showCapacityRow />

      <section className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {/* Monitoring */}
        <div className="bs-card p-5 space-y-4">
          <div className="flex items-start gap-3">
            <Activity className="w-5 h-5 text-brand mt-0.5 shrink-0" />
            <div>
              <h2 className="text-[16px] font-bold text-ink-primary">Monitoring</h2>
              <p className="text-xs text-ink-secondary">Control how BatterySense AI collects battery data.</p>
            </div>
          </div>

          <div className="flex items-center justify-between gap-4 pt-2 border-t border-surface-border/70">
            <label htmlFor="sampling-interval" className="text-sm font-medium text-ink-primary">
              Sampling interval
            </label>
            <select
              id="sampling-interval"
              value={form.sampling_interval_seconds}
              onChange={(e) => setForm({ ...form, sampling_interval_seconds: Number(e.target.value) })}
              className="bg-white border border-surface-border rounded-xl px-3 py-1.5 text-sm font-medium outline-none focus:border-brand"
            >
              <option value={15}>15 seconds</option>
              <option value={30}>30 seconds</option>
              <option value={60}>60 seconds</option>
              <option value={120}>2 minutes</option>
              <option value={300}>5 minutes</option>
            </select>
          </div>

          <div className="flex items-center justify-between gap-4 pt-2 border-t border-surface-border/70">
            <div>
              <p className="text-sm font-medium text-ink-primary">Background monitoring</p>
              <p className="text-xs text-ink-secondary">
                Continue collecting battery data in the background for analysis and predictions.
              </p>
            </div>
            <Toggle
              checked={form.background_monitoring}
              onChange={(val) => setForm({ ...form, background_monitoring: val })}
              label="Toggle background monitoring"
            />
          </div>
        </div>

        {/* Predictions */}
        <div className="bs-card p-5 space-y-4">
          <div className="flex items-start gap-3">
            <BarChart3 className="w-5 h-5 text-brand mt-0.5 shrink-0" />
            <div>
              <h2 className="text-[16px] font-bold text-ink-primary">Predictions</h2>
              <p className="text-xs text-ink-secondary">Configure battery predictions and model updates.</p>
            </div>
          </div>

          <div className="flex items-center justify-between gap-4 pt-2 border-t border-surface-border/70">
            <div>
              <p className="text-sm font-medium text-ink-primary">Discharge target</p>
              <p className="text-xs text-ink-secondary">Target battery level for runtime predictions.</p>
            </div>
            <select
              value={form.discharge_endpoint_percent}
              onChange={(e) => setForm({ ...form, discharge_endpoint_percent: Number(e.target.value) })}
              className="bg-white border border-surface-border rounded-xl px-3 py-1.5 text-sm font-medium outline-none focus:border-brand"
            >
              <option value={5}>5%</option>
              <option value={10}>10%</option>
              <option value={15}>15%</option>
              <option value={20}>20%</option>
              <option value={25}>25%</option>
            </select>
          </div>

          <div className="flex items-center justify-between gap-4 pt-2 border-t border-surface-border/70">
            <div>
              <p className="text-sm font-medium text-ink-primary">Auto-retraining</p>
              <p className="text-xs text-ink-secondary">
                Automatically retrain local models when sufficient genuine telemetry is collected.
              </p>
            </div>
            <Toggle
              checked={form.auto_retrain}
              onChange={(val) => setForm({ ...form, auto_retrain: val })}
              label="Toggle auto retraining"
            />
          </div>
        </div>

        {/* Notifications */}
        <div className="bs-card p-5 space-y-3">
          <div className="flex items-start gap-3">
            <Bell className="w-5 h-5 text-brand mt-0.5 shrink-0" />
            <div>
              <h2 className="text-[16px] font-bold text-ink-primary">Notifications</h2>
              <p className="text-xs text-ink-secondary">Choose which battery alerts you want to receive.</p>
            </div>
          </div>

          <div className="space-y-3 pt-2 border-t border-surface-border/70">
            <label className="flex items-start gap-2.5 text-sm cursor-pointer">
              <input
                type="checkbox"
                checked={form.notify_low_battery}
                onChange={(e) => setForm({ ...form, notify_low_battery: e.target.checked })}
                className="mt-1 accent-brand w-4 h-4 rounded"
              />
              <span>
                <span className="font-medium text-ink-primary block">Low battery alert</span>
                <span className="text-xs text-ink-secondary">
                  Notify when battery level falls to or below the discharge target ({form.discharge_endpoint_percent}%).
                </span>
              </span>
            </label>
            <label className="flex items-start gap-2.5 text-sm cursor-pointer">
              <input
                type="checkbox"
                checked={form.notify_high_discharge}
                onChange={(e) => setForm({ ...form, notify_high_discharge: e.target.checked })}
                className="mt-1 accent-brand w-4 h-4 rounded"
              />
              <span>
                <span className="font-medium text-ink-primary block">High discharge rate alert</span>
                <span className="text-xs text-ink-secondary">
                  Notify when power discharge is unusually high relative to baseline.
                </span>
              </span>
            </label>
            <label className="flex items-start gap-2.5 text-sm cursor-pointer">
              <input
                type="checkbox"
                checked={form.notify_health_change}
                onChange={(e) => setForm({ ...form, notify_health_change: e.target.checked })}
                className="mt-1 accent-brand w-4 h-4 rounded"
              />
              <span>
                <span className="font-medium text-ink-primary block">Battery health change alert</span>
                <span className="text-xs text-ink-secondary">
                  Notify when measured battery health drops noticeably.
                </span>
              </span>
            </label>
          </div>
        </div>

        {/* Local data */}
        <div className="bs-card p-5 space-y-4">
          <div className="flex items-start gap-3">
            <Database className="w-5 h-5 text-brand mt-0.5 shrink-0" />
            <div>
              <h2 className="text-[16px] font-bold text-ink-primary">Local data</h2>
              <p className="text-xs text-ink-secondary">Manage stored battery data and export it for your records.</p>
            </div>
          </div>

          <div className="flex items-center justify-between gap-4 pt-2 border-t border-surface-border/70">
            <div>
              <p className="text-sm font-medium text-ink-primary">Data retention</p>
              <p className="text-xs text-ink-secondary">How long to keep collected battery data on this device.</p>
            </div>
            <select
              value={form.retention_days}
              onChange={(e) => setForm({ ...form, retention_days: Number(e.target.value) })}
              className="bg-white border border-surface-border rounded-xl px-3 py-1.5 text-sm font-medium outline-none focus:border-brand"
            >
              <option value={7}>7 days</option>
              <option value={30}>30 days</option>
              <option value={90}>90 days</option>
              <option value={180}>180 days</option>
            </select>
          </div>

          <div className="flex items-center justify-between gap-4 pt-2 border-t border-surface-border/70">
            <div>
              <p className="text-sm font-medium text-ink-primary">Export data</p>
              <p className="text-xs text-ink-secondary">Save your battery telemetry as a CSV file.</p>
            </div>
            <a
              href={csvExportUrl()}
              download="batterysense_telemetry.csv"
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl border border-surface-border text-sm font-semibold text-ink-primary hover:bg-surface-bg"
            >
              <Download className="w-4 h-4 text-brand" />
              Export Data
            </a>
          </div>
        </div>
      </section>

      {/* Bottom Privacy Bar + Save Settings */}
      <section className="flex flex-wrap items-center justify-between gap-4 p-4 rounded-2xl bg-brand-soft/60 border border-brand-border">
        <div className="flex items-center gap-3">
          <Shield className="w-5 h-5 text-brand shrink-0" />
          <div>
            <p className="text-sm font-bold text-ink-primary">Data stays on this device</p>
            <p className="text-xs text-ink-secondary">
              BatterySense AI stores and analyzes your battery data locally. It is not sent to any external service.
            </p>
          </div>
        </div>

        <div className="flex items-center gap-3">
          {savedMsg && (
            <span className="inline-flex items-center gap-1 text-xs font-semibold text-brand">
              <CheckCircle2 className="w-4 h-4" />
              {savedMsg}
            </span>
          )}
          {error && <span className="text-xs text-[#b42318]">{error}</span>}
          <button
            type="button"
            onClick={() => void handleSave()}
            disabled={saving}
            className="inline-flex items-center gap-2 px-6 py-2.5 rounded-xl bg-brand hover:bg-brand-hover disabled:opacity-60 text-white text-sm font-semibold"
          >
            {saving && <Loader2 className="w-4 h-4 animate-spin" />}
            Save Settings
          </button>
        </div>
      </section>
    </>
  );
}
