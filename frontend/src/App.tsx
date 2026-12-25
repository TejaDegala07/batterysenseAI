import { Suspense, lazy, useState } from "react";
import { Loader2 } from "lucide-react";
import { useBatterySense } from "./hooks/useBatterySense";
import { DashboardLayout } from "./layouts/DashboardLayout";
import type { PageId } from "./types/api";

const OverviewPage = lazy(() =>
  import("./pages/OverviewPage").then((m) => ({ default: m.OverviewPage }))
);
const BatteryHealthPage = lazy(() =>
  import("./pages/BatteryHealthPage").then((m) => ({ default: m.BatteryHealthPage }))
);
const ApplicationsPage = lazy(() =>
  import("./pages/ApplicationsPage").then((m) => ({ default: m.ApplicationsPage }))
);
const StartupAppsPage = lazy(() =>
  import("./pages/StartupAppsPage").then((m) => ({ default: m.StartupAppsPage }))
);
const AnalyticsPage = lazy(() =>
  import("./pages/AnalyticsPage").then((m) => ({ default: m.AnalyticsPage }))
);
const RecommendationsPage = lazy(() =>
  import("./pages/RecommendationsPage").then((m) => ({ default: m.RecommendationsPage }))
);
const WhatIfPage = lazy(() =>
  import("./pages/WhatIfPage").then((m) => ({ default: m.WhatIfPage }))
);
const AlertsPage = lazy(() =>
  import("./pages/AlertsPage").then((m) => ({ default: m.AlertsPage }))
);
const ReportsPage = lazy(() =>
  import("./pages/ReportsPage").then((m) => ({ default: m.ReportsPage }))
);
const SettingsPage = lazy(() =>
  import("./pages/SettingsPage").then((m) => ({ default: m.SettingsPage }))
);

const PAGE_META: Record<PageId, { title: string; subtitle?: string }> = {
  overview: {
    title: "Overview",
    subtitle: "Real-time battery status, system activity, and AI-powered insights",
  },
  "battery-health": { title: "Battery Health" },
  applications: { title: "Applications" },
  "startup-apps": { title: "Startup Apps" },
  analytics: { title: "Analytics" },
  recommendations: {
    title: "AI Recommendations",
    subtitle:
      "Personalized, evidence-based recommendations to extend your runtime and maintain long-term battery health.",
  },
  "what-if": { title: "What-If Analysis" },
  alerts: { title: "Alerts" },
  reports: { title: "Reports" },
  settings: {
    title: "Settings",
    subtitle: "Configure monitoring, predictions, notifications, and local data for BatterySense AI.",
  },
};

function PageLoader() {
  return (
    <div className="bs-card p-10 flex items-center justify-center gap-2.5 text-ink-secondary text-sm">
      <Loader2 className="w-4 h-4 animate-spin text-brand" />
      <span>Loading view...</span>
    </div>
  );
}

export function App() {
  const [activePage, setActivePage] = useState<PageId>("overview");
  const {
    scan,
    history,
    alertsState,
    setAlertsState,
    settings,
    setSettings,
    range,
    loading,
    scanning,
    error,
    scanMessage,
    changeRange,
    analyseBattery,
  } = useBatterySense();

  const meta = PAGE_META[activePage];

  const renderPage = () => {
    if (loading) {
      return (
        <div className="bs-card p-12 flex items-center justify-center gap-3 text-ink-secondary text-sm">
          <Loader2 className="w-5 h-5 animate-spin text-brand" />
          <span>Connecting to local BatterySense backend...</span>
        </div>
      );
    }

    switch (activePage) {
      case "overview":
        return (
          <OverviewPage
            scan={scan}
            history={history}
            range={range}
            onRangeChange={changeRange}
            onNavigate={setActivePage}
          />
        );
      case "battery-health":
        return <BatteryHealthPage scan={scan} history={history} />;
      case "applications":
        return <ApplicationsPage scan={scan} />;
      case "startup-apps":
        return <StartupAppsPage scan={scan} />;
      case "analytics":
        return (
          <AnalyticsPage
            scan={scan}
            history={history}
            range={range}
            onRangeChange={changeRange}
          />
        );
      case "recommendations":
        return <RecommendationsPage scan={scan} />;
      case "what-if":
        return <WhatIfPage scan={scan} />;
      case "alerts":
        return (
          <AlertsPage
            scan={scan}
            alertsState={alertsState}
            onAlertsUpdated={setAlertsState}
          />
        );
      case "reports":
        return <ReportsPage scan={scan} />;
      case "settings":
        return (
          <SettingsPage
            scan={scan}
            settings={settings}
            onSettingsSaved={setSettings}
          />
        );
    }
  };

  return (
    <DashboardLayout
      activePage={activePage}
      onSelectPage={setActivePage}
      title={meta.title}
      subtitle={meta.subtitle}
      lastScanIso={scan?.metadata?.recorded_at}
      scanning={scanning}
      onAnalyse={analyseBattery}
      error={error}
      scanMessage={scanMessage}
    >
      <Suspense fallback={<PageLoader />}>{renderPage()}</Suspense>
    </DashboardLayout>
  );
}

export default App;
