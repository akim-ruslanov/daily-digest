import { useCallback, useEffect, useState } from "react";
import { Moon, RefreshCw, Sun } from "lucide-react";
import { ArchivePage } from "./components/ArchivePage";
import { ReportView } from "./components/ReportView";
import { useTheme } from "./hooks/useTheme";
import { Link, RouterProvider, useRouter } from "./lib/router";
import type { ReportsListResponse } from "./types";

function AppShell() {
  const [theme, toggleTheme] = useTheme();
  const { route, navigate } = useRouter();
  const [indexData, setIndexData] = useState<ReportsListResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const fetchIndex = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetch("/api/reports");
      if (!res.ok) throw new Error(`API returned ${res.status}`);
      setIndexData((await res.json()) as ReportsListResponse);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void fetchIndex();
  }, [fetchIndex]);

  useEffect(() => {
    if (route.view === "latest" && indexData) {
      navigate(indexData.latest_stem ? `/reports/${indexData.latest_stem}` : "/", true);
    }
  }, [route.view, indexData, navigate]);

  useEffect(() => {
    if (!indexData || route.view === "report") return;
    const base = indexData.config.title || "Daily Briefing";
    if (route.view === "daily") document.title = `Daily Reports — ${base}`;
    else if (route.view === "one-off") document.title = `One-Off Reports — ${base}`;
    else document.title = base;
  }, [indexData, route.view]);

  const siteTitle = indexData?.config.title ?? "Daily Briefing";
  const dailyCount = indexData?.counts.daily ?? 0;
  const oneOffCount = indexData?.counts.one_off ?? 0;
  const metaLine = indexData
    ? `${dailyCount} daily · ${oneOffCount} one-off · Updated ${indexData.updated_at}`
    : "Loading reports...";

  return (
    <div className={route.view === "report" ? "container container-wide" : "container"}>
      <header className="site-header">
        <div>
          <h1 className="site-title">
            <Link to="/">{siteTitle}</Link>
          </h1>
          <div className="meta">{metaLine}</div>
        </div>

        <nav className="header-controls" aria-label="Primary">
          <div className="site-nav">
            <Link className={route.view === "overview" ? "nav-tab is-active" : "nav-tab"} to="/">
              Overview
            </Link>
            <Link className={route.view === "daily" ? "nav-tab is-active" : "nav-tab"} to="/daily">
              Daily <span className="nav-count">{dailyCount}</span>
            </Link>
            <Link className={route.view === "one-off" ? "nav-tab is-active" : "nav-tab"} to="/one-offs">
              One-Offs <span className="nav-count">{oneOffCount}</span>
            </Link>
          </div>

          <button
            type="button"
            className="icon-btn"
            onClick={() => void fetchIndex()}
            title="Refresh report list"
            aria-label="Refresh report list"
          >
            <RefreshCw size={15} />
          </button>
          <button
            type="button"
            className="icon-btn"
            onClick={toggleTheme}
            title={`Switch to ${theme === "dark" ? "light" : "dark"} mode`}
            aria-label="Toggle color theme"
          >
            {theme === "dark" ? <Sun size={15} /> : <Moon size={15} />}
          </button>
        </nav>
      </header>

      <main>
        {route.view === "report" ? (
          <ReportView stem={route.stem} theme={theme} />
        ) : error ? (
          <section className="summary-box">
            <h2>Unable to load reports</h2>
            <p className="meta">{error}</p>
          </section>
        ) : loading && !indexData ? (
          <section className="summary-box">
            <p className="meta">Loading reports&hellip;</p>
          </section>
        ) : (
          <ArchivePage
            mode={route.view === "daily" ? "daily" : route.view === "one-off" ? "one-off" : "overview"}
            reports={indexData?.reports ?? []}
          />
        )}
      </main>

      <footer>
        Hosted locally &middot; Rendered live from Markdown &amp; JSON via{" "}
        <code>Shiki</code>, <code>Mermaid</code> &amp; <code>Vega-Lite</code>
      </footer>
    </div>
  );
}

export function App() {
  return (
    <RouterProvider>
      <AppShell />
    </RouterProvider>
  );
}
