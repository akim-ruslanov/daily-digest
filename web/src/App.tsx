import { useCallback, useEffect, useState } from "react";
import { Moon, RefreshCw, Sun } from "lucide-react";
import { ArchivePage } from "./components/ArchivePage";
import { ReportView } from "./components/ReportView";
import { useTheme } from "./hooks/useTheme";
import { Link, RouterProvider, useRouter } from "./lib/router";
import type { ReportsListResponse } from "./types";

function formatEditionDate(): string {
  try {
    return new Intl.DateTimeFormat("en-US", {
      weekday: "long",
      year: "numeric",
      month: "long",
      day: "numeric",
    }).format(new Date());
  } catch {
    return new Date().toDateString();
  }
}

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
  const editionDate = formatEditionDate();
  const editionStatus = indexData
    ? `${dailyCount} Daily · ${oneOffCount} Deep Dives · Updated ${indexData.updated_at}`
    : "Loading edition…";

  return (
    <div className={route.view === "report" ? "container container-article" : "container"}>
      <header className="masthead">
        <div className="masthead-utility">
          <div className="masthead-date">
            <span className="masthead-date-main">{editionDate}</span>
            <span className="masthead-sub">Local Broadsheet Edition</span>
          </div>

          <div className="masthead-actions">
            <span className="masthead-edition-meta">{editionStatus}</span>
            <button
              type="button"
              className="icon-btn"
              onClick={() => void fetchIndex()}
              title="Refresh edition"
              aria-label="Refresh report list"
            >
              <RefreshCw size={14} />
            </button>
            <button
              type="button"
              className="icon-btn"
              onClick={toggleTheme}
              title={`Switch to ${theme === "dark" ? "light" : "dark"} mode`}
              aria-label="Toggle color theme"
            >
              {theme === "dark" ? <Sun size={14} /> : <Moon size={14} />}
            </button>
          </div>
        </div>

        <div className="masthead-title-row">
          <h1 className="site-title">
            <Link to="/">{siteTitle}</Link>
          </h1>
          <p className="masthead-motto">Markets, Engineering &amp; Self-Hosted Dispatches</p>
        </div>

        <nav className="section-nav" aria-label="Primary">
          <Link className={route.view === "overview" ? "nav-tab is-active" : "nav-tab"} to="/">
            Front Page
          </Link>
          <span className="nav-sep" aria-hidden="true">
            &middot;
          </span>
          <Link className={route.view === "daily" ? "nav-tab is-active" : "nav-tab"} to="/daily">
            Daily Briefings <span className="nav-count">{dailyCount}</span>
          </Link>
          <span className="nav-sep" aria-hidden="true">
            &middot;
          </span>
          <Link className={route.view === "one-off" ? "nav-tab is-active" : "nav-tab"} to="/one-offs">
            Deep Dives &amp; Walkthroughs <span className="nav-count">{oneOffCount}</span>
          </Link>
        </nav>
      </header>

      <main>
        {route.view === "report" ? (
          <ReportView stem={route.stem} theme={theme} />
        ) : error ? (
          <section className="summary-box">
            <h2>Unable to Load Edition</h2>
            <p className="meta">{error}</p>
          </section>
        ) : loading && !indexData ? (
          <section className="summary-box">
            <p className="meta">Typesetting today&rsquo;s edition&hellip;</p>
          </section>
        ) : (
          <ArchivePage
            mode={route.view === "daily" ? "daily" : route.view === "one-off" ? "one-off" : "overview"}
            reports={indexData?.reports ?? []}
          />
        )}
      </main>

      <footer className="colophon">
        <div className="colophon-title">{siteTitle}</div>
        <div className="colophon-meta">
          Hosted locally &middot; Rendered live from Markdown &amp; JSON via{" "}
          <code>Shiki</code>, <code>Mermaid</code> &amp; <code>Vega-Lite</code>
        </div>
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
