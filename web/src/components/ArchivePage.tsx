import { useMemo, useState } from "react";
import { ArrowRight, Search, X } from "lucide-react";
import { Link } from "../lib/router";
import type { ReportSummary } from "../types";
import { CapabilityPills, CategoryBadge, formatEditorialDate, TagList } from "./ReportMeta";

interface ArchivePageProps {
  mode: "overview" | "daily" | "one-off";
  reports: ReportSummary[];
}

function BroadsheetList({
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
    return <p className="meta empty-note">No matching dispatches in this section.</p>;
  }

  return (
    <div className="broadsheet-grid">
      {reports.map((r) => (
        <article key={r.stem} className="story-item">
          <div className="story-kicker-row">
            <span className="story-date">{formatEditorialDate(r.date)}</span>
            {showKindBadge && <CategoryBadge report={r} />}
            <CapabilityPills report={r} compact />
          </div>
          <h3 className="story-headline">
            <Link to={`/reports/${r.stem}`}>{r.title}</Link>
          </h3>
          <p className="story-deck">{r.summary}</p>
          <TagList tags={r.tags} activeTag={activeTag} onSelectTag={onSelectTag} />
        </article>
      ))}
    </div>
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
        <h2>No Editions Published Yet</h2>
        <p>
          Drop a Markdown report into <code>data/reports/YYYY-MM-DD.md</code> or run{" "}
          <code>./scripts/run_report.sh</code> to publish your first daily briefing.
        </p>
      </section>
    );
  }

  const dailyAll = reports.filter((r) => r.kind === "daily");
  const oneOffAll = reports.filter((r) => r.kind === "one-off");
  const filteredDaily = filtered.filter((r) => r.kind === "daily");
  const filteredOneOff = filtered.filter((r) => r.kind === "one-off");
  const isFiltering = Boolean(query.trim() || activeTag);

  // Front Page composition: newest story leads; complementary category + recent wire fill the rail
  const leadStory = reports[0];
  const companionStory =
    leadStory?.kind === "daily" ? oneOffAll[0] : dailyAll[0];
  const featuredStems = new Set(
    [leadStory?.stem, companionStory?.stem].filter((s): s is string => Boolean(s))
  );
  const wireStories = reports.filter((r) => !featuredStems.has(r.stem)).slice(0, 3);

  return (
    <>
      {mode === "overview" && !isFiltering && leadStory && (
        <section className="frontpage" aria-label="Front Page">
          <div className={companionStory || wireStories.length ? "frontpage-grid" : "frontpage-grid is-single"}>
            <article className="lead-story">
              <div className="lead-kicker-row">
                <span className="kicker kicker-accent">
                  {leadStory.kind === "daily" ? "Today\u2019s Briefing" : "Lead Feature"}
                </span>
                <span className="story-date">{formatEditorialDate(leadStory.date)}</span>
                <CapabilityPills report={leadStory} compact />
              </div>

              <h2 className="lead-headline">
                <Link to={`/reports/${leadStory.stem}`}>{leadStory.title}</Link>
              </h2>

              <p className="lead-deck">{leadStory.summary}</p>

              <div className="lead-footer">
                <Link className="continue-link" to={`/reports/${leadStory.stem}`}>
                  <span>Read full dispatch</span>
                  <ArrowRight size={14} />
                </Link>
                <TagList tags={leadStory.tags} activeTag={activeTag} onSelectTag={toggleTag} />
              </div>
            </article>

            {(companionStory || wireStories.length > 0) && (
              <aside className="frontpage-rail" aria-label="In This Edition">
                {companionStory && (
                  <article className="rail-feature">
                    <div className="story-kicker-row">
                      <span className="kicker">
                        {companionStory.kind === "daily"
                          ? "Latest Daily Briefing"
                          : `Latest ${companionStory.category_label}`}
                      </span>
                      <span className="story-date">{formatEditorialDate(companionStory.date)}</span>
                    </div>
                    <h3 className="rail-headline">
                      <Link to={`/reports/${companionStory.stem}`}>{companionStory.title}</Link>
                    </h3>
                    <p className="rail-deck">{companionStory.summary}</p>
                  </article>
                )}

                {wireStories.length > 0 && (
                  <div className="wire-block">
                    <div className="wire-label">Also in the Archive</div>
                    <ul className="wire-list">
                      {wireStories.map((w) => (
                        <li key={w.stem} className="wire-item">
                          <div className="wire-meta">
                            <span className="story-date">{formatEditorialDate(w.date)}</span>
                            <span className="wire-cat">{w.category_label}</span>
                          </div>
                          <Link className="wire-title" to={`/reports/${w.stem}`}>
                            {w.title}
                          </Link>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </aside>
            )}
          </div>
        </section>
      )}

      {mode !== "overview" && (
        <div className="section-banner">
          <div className="section-banner-kicker">
            {mode === "daily" ? "Section A · Scheduled Dispatches" : "Section B · Technical Desk"}
          </div>
          <h2 className="section-banner-title">
            {mode === "daily" ? "Daily Briefings" : "Deep Dives & Technical Walkthroughs"}
          </h2>
          <p className="section-banner-deck">
            {mode === "daily"
              ? "Scheduled morning dispatches covering markets, AI tooling, and self-hosted infrastructure."
              : "In-depth code walkthroughs, architecture reviews, interactive charts, and protocol essays."}
          </p>
        </div>
      )}

      <div className="filter-bar">
        <div className="search-input-wrap">
          <Search size={15} className="search-icon" />
          <input
            type="search"
            className="search-input"
            placeholder="Search the archive by headline, summary, date, or topic…"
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
        {allTags.length > 0 && (
          <div className="topic-index-row">
            <span className="topic-index-label">Index:</span>
            <TagList tags={allTags} activeTag={activeTag} onSelectTag={toggleTag} />
          </div>
        )}
      </div>

      {mode === "overview" ? (
        <>
          <section className="topic-section" id="daily-reports">
            <div className="section-head">
              <h2>
                Daily Briefings <span className="section-count">{filteredDaily.length}</span>
              </h2>
              <Link className="section-link" to="/daily">
                All Daily &rarr;
              </Link>
            </div>
            <BroadsheetList
              reports={filteredDaily}
              showKindBadge={false}
              activeTag={activeTag}
              onSelectTag={toggleTag}
            />
          </section>

          <section className="topic-section" id="one-off-reports">
            <div className="section-head">
              <h2>
                Deep Dives &amp; Walkthroughs{" "}
                <span className="section-count">{filteredOneOff.length}</span>
              </h2>
              <Link className="section-link" to="/one-offs">
                All Deep Dives &rarr;
              </Link>
            </div>
            <BroadsheetList
              reports={filteredOneOff}
              showKindBadge={true}
              activeTag={activeTag}
              onSelectTag={toggleTag}
            />
          </section>
        </>
      ) : (
        <section className="topic-section">
          <BroadsheetList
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
