import { useEffect, useState } from "react";
import { ArrowLeft } from "lucide-react";
import type { ThemeMode } from "../hooks/useTheme";
import { Link } from "../lib/router";
import type { ReportDetail } from "../types";
import { InlineText } from "./InlineText";
import { LegacyJsonReport } from "./LegacyJsonReport";
import { extractMarkdownSections, MarkdownRenderer } from "./MarkdownRenderer";
import { MarketTable } from "./MarketTable";
import { CapabilityPills, CategoryBadge, formatEditorialDate, TagList } from "./ReportMeta";

export function ReportView({ stem, theme }: { stem: string; theme: ThemeMode }) {
  const [report, setReport] = useState<ReportDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);

    fetch(`/api/reports/${encodeURIComponent(stem)}`)
      .then(async (res) => {
        if (!res.ok) {
          const errBody = (await res.json().catch(() => ({}))) as { error?: string };
          throw new Error(errBody.error || `Failed to load report (${res.status})`);
        }
        return (await res.json()) as ReportDetail;
      })
      .then((data) => {
        if (!cancelled) {
          setReport(data);
          document.title = data.title;
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof Error ? err.message : String(err));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [stem]);

  if (loading) {
    return (
      <div className="summary-box">
        <p className="meta">Typesetting dispatch&hellip;</p>
      </div>
    );
  }

  if (error || !report) {
    return (
      <div className="summary-box">
        <h2>Unable to Load Dispatch</h2>
        <p className="meta">{error ?? "Report not found."}</p>
        <p>
          <Link to="/">&larr; Return to Front Page</Link>
        </p>
      </div>
    );
  }

  const backTarget = report.kind === "daily" ? "/daily" : "/one-offs";
  const backLabel = report.kind === "daily" ? "Daily Briefings" : "Deep Dives";
  const sectionLinks =
    report.format === "markdown"
      ? [
          ...(report.markets.length > 0 ? [{ id: "market-movements", title: "Markets" }] : []),
          ...extractMarkdownSections(report.markdown),
        ]
      : [];

  return (
    <article className="report-detail">
      <div className="report-subnav">
        <Link className="back-link" to={backTarget}>
          <ArrowLeft size={14} />
          <span>Back to {backLabel}</span>
        </Link>
        <CapabilityPills report={report} format={report.format} />
      </div>

      <header className="report-hero">
        <div className="report-kicker-wrap">
          <CategoryBadge report={report} />
        </div>
        <h1>{report.title}</h1>
        {report.summary && <p className="report-standfirst">{report.summary}</p>}
        <div className="report-byline">
          <div className="report-dateline">
            <time dateTime={report.date}>{formatEditorialDate(report.date)}</time>
            <span className="dateline-sep" aria-hidden="true">
              &middot;
            </span>
            <span>Updated {report.generated_at}</span>
            {report.generated_by && (
              <>
                <span className="dateline-sep" aria-hidden="true">
                  &middot;
                </span>
                <span>via {report.generated_by}</span>
              </>
            )}
          </div>
          <TagList tags={report.tags} />
        </div>
        {sectionLinks.length >= 2 && (
          <nav className="section-jump-bar" aria-label="Briefing sections">
            <span className="jump-label">Sections</span>
            <div className="jump-links">
              {sectionLinks.map((sec) => (
                <a key={sec.id} className="jump-link" href={`#${sec.id}`}>
                  {sec.title}
                </a>
              ))}
            </div>
          </nav>
        )}
      </header>

      {report.executive_summary.length > 0 && (
        <section className="summary-box editorial-briefing" aria-label="Executive Summary">
          <div className="briefing-kicker">Key Takeaways</div>
          <h2>Executive Summary</h2>
          <ul>
            {report.executive_summary.map((point, idx) => (
              <li key={idx}>
                <InlineText text={point} />
              </li>
            ))}
          </ul>
        </section>
      )}

      {report.markets.length > 0 && (
        <MarketTable markets={report.markets} status={report.market_status} />
      )}

      {report.format === "markdown" ? (
        <MarkdownRenderer markdown={report.markdown} theme={theme} />
      ) : (
        <LegacyJsonReport sections={report.sections} theme={theme} />
      )}

      {report.notes.length > 0 && (
        <section className="topic-section endnotes-section">
          <h2>Sources &amp; Editorial Notes</h2>
          <ul className="notes-list">
            {report.notes.map((note, idx) => (
              <li key={idx}>
                <InlineText text={note} />
              </li>
            ))}
          </ul>
        </section>
      )}
    </article>
  );
}
