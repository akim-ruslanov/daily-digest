import { useMemo, useState } from "react";
import { Search, X } from "lucide-react";
import { Link } from "../lib/router";
import type { ReportSummary } from "../types";
import { CapabilityPills, CategoryBadge, TagList } from "./ReportMeta";

interface ArchivePageProps {
  mode: "overview" | "daily" | "one-off";
  reports: ReportSummary[];
}

function ArchiveList({
  reports,
  showKindBadge,
  activeTag,
  onSelectTag,
}: {
  reports: ReportSummary[];
  showKindBadge: boolean;
  activeTag: string | null;
  onSelectTag: (tag: string) => void;
}) {
  if (!reports.length) {
    return <p className="meta">No matching reports.</p>;
  }

  return (
    <ul className="archive-list">
      {reports.map((r) => (
        <li key={r.stem}>
          <div className="archive-head">
            <span className="archive-date">{r.date}</span>
            {showKindBadge && <CategoryBadge report={r} />}
            <CapabilityPills report={r} compact />
          </div>
          <strong>
            <Link to={`/reports/${r.stem}`}>{r.title}</Link>
          </strong>
          <span className="meta">{r.summary}</span>
          <TagList tags={r.tags} activeTag={activeTag} onSelectTag={onSelectTag} />
        </li>
      ))}
    </ul>
  );
}

export function ArchivePage({ mode, reports }: ArchivePageProps) {
  const [query, setQuery] = useState("");
  const [activeTag, setActiveTag] = useState<string | null>(null);

  const scopedReports = useMemo(() => {
    if (mode === "daily") return reports.filter((r) => r.kind === "daily");
    if (mode === "one-off") return reports.filter((r) => r.kind === "one-off");
    return reports;
  }, [mode, reports]);

  const allTags = useMemo(() => {
    const counts = new Map<string, number>();
    for (const r of scopedReports) {
      for (const t of r.tags) counts.set(t, (counts.get(t) ?? 0) + 1);
    }
    return [...counts.entries()]
      .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
      .slice(0, 14)
      .map(([tag]) => tag);
  }, [scopedReports]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return scopedReports.filter((r) => {
      if (activeTag && !r.tags.includes(activeTag)) return false;
      if (!q) return true;
      return (
        r.title.toLowerCase().includes(q) ||
        r.summary.toLowerCase().includes(q) ||
        r.date.includes(q) ||
        r.tags.some((t) => t.includes(q))
      );
    });
  }, [scopedReports, query, activeTag]);

  const toggleTag = (tag: string) => setActiveTag((prev) => (prev === tag ? null : tag));

  if (reports.length === 0) {
    return (
      <section className="summary-box">
        <h2>No Reports Yet</h2>
        <p>
          Drop a Markdown report into <code>data/reports/YYYY-MM-DD.md</code> or run{" "}
          <code>./scripts/run_report.sh</code> to generate your first daily briefing.
        </p>
      </section>
    );
  }

  const dailyAll = reports.filter((r) => r.kind === "daily");
  const oneOffAll = reports.filter((r) => r.kind === "one-off");
  const filteredDaily = filtered.filter((r) => r.kind === "daily");
  const filteredOneOff = filtered.filter((r) => r.kind === "one-off");
  const isFiltering = Boolean(query.trim() || activeTag);

  return (
    <>
      {mode === "overview" && !isFiltering && (
        <div className={dailyAll.length && oneOffAll.length ? "spotlight-grid" : "spotlight-grid is-single"}>
          <section className="summary-box spotlight-card">
            <div className="spotlight-kicker">
              Latest Daily Report {dailyAll[0] ? `· ${dailyAll[0].date}` : ""}
            </div>
            {dailyAll[0] ? (
              <>
                <p className="spotlight-title">
                  <Link to={`/reports/${dailyAll[0].stem}`}>
                    <strong>{dailyAll[0].title}</strong>
                  </Link>
                </p>
                <p>{dailyAll[0].summary}</p>
              </>
            ) : (
              <p className="meta">
                No daily briefings yet. Run <code>./scripts/run_report.sh</code> to generate one.
              </p>
            )}
          </section>

          {oneOffAll[0] && (
            <section className="summary-box spotlight-card spotlight-one-off">
              <div className="spotlight-kicker">
                Latest {oneOffAll[0].category_label} &middot; {oneOffAll[0].date}
              </div>
              <p className="spotlight-title">
                <Link to={`/reports/${oneOffAll[0].stem}`}>
                  <strong>{oneOffAll[0].title}</strong>
                </Link>
              </p>
              <p>{oneOffAll[0].summary}</p>
              <TagList tags={oneOffAll[0].tags} onSelectTag={toggleTag} />
            </section>
          )}
        </div>
      )}

      <div className="filter-bar">
        <div className="search-input-wrap">
          <Search size={15} className="search-icon" />
          <input
            type="search"
            className="search-input"
            placeholder="Search titles, summaries, dates, or tags..."
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            aria-label="Search reports"
          />
          {query && (
            <button
              type="button"
              className="search-clear"
              onClick={() => setQuery("")}
              aria-label="Clear search"
            >
              <X size={14} />
            </button>
          )}
        </div>
        <TagList tags={allTags} activeTag={activeTag} onSelectTag={toggleTag} />
      </div>

      {mode === "overview" ? (
        <>
          <section className="topic-section" id="daily-reports">
            <div className="section-head">
              <h2>
                Daily Reports <span className="section-count">{filteredDaily.length}</span>
              </h2>
              <Link className="section-link" to="/daily">
                View all daily &rarr;
              </Link>
            </div>
            <ArchiveList
              reports={filteredDaily}
              showKindBadge={false}
              activeTag={activeTag}
              onSelectTag={toggleTag}
            />
          </section>

          <section className="topic-section" id="one-off-reports">
            <div className="section-head">
              <h2>
                One-Off Reports &amp; Walkthroughs{" "}
                <span className="section-count">{filteredOneOff.length}</span>
              </h2>
              <Link className="section-link" to="/one-offs">
                View all one-offs &rarr;
              </Link>
            </div>
            <ArchiveList
              reports={filteredOneOff}
              showKindBadge={true}
              activeTag={activeTag}
              onSelectTag={toggleTag}
            />
          </section>
        </>
      ) : (
        <section className="topic-section">
          <p className="meta">
            {mode === "daily"
              ? "Scheduled daily market, tech, and infrastructure briefings."
              : "Ad-hoc code walkthroughs, architecture reviews, charts, and deep dives."}
          </p>
          <ArchiveList
            reports={filtered}
            showKindBadge={mode !== "daily"}
            activeTag={activeTag}
            onSelectTag={toggleTag}
          />
        </section>
      )}
    </>
  );
}
