import { useEffect, useState } from "react";
import { ArrowLeft } from "lucide-react";
import type { ThemeMode } from "../hooks/useTheme";
import { Link } from "../lib/router";
import type { ReportDetail } from "../types";
import { InlineText } from "./InlineText";
import { LegacyJsonReport } from "./LegacyJsonReport";
import { MarkdownRenderer } from "./MarkdownRenderer";
import { MarketTable } from "./MarketTable";
import { CapabilityPills, CategoryBadge, TagList } from "./ReportMeta";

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
        <p className="meta">Loading report&hellip;</p>
      </div>
    );
  }

  if (error || !report) {
    return (
      <div className="summary-box">
        <h2>Unable to load report</h2>
        <p className="meta">{error ?? "Report not found."}</p>
        <p>
          <Link to="/">&larr; Back to overview</Link>
        </p>
      </div>
    );
  }

  const backTarget = report.kind === "daily" ? "/daily" : "/one-offs";
  const backLabel = report.kind === "daily" ? "Daily Reports" : "One-Off Reports";

  return (
    <div className="report-detail">
      <div className="report-subnav">
        <Link className="back-link" to={backTarget}>
          <ArrowLeft size={15} />
          <span>Back to {backLabel}</span>
        </Link>
        <CapabilityPills report={report} format={report.format} />
      </div>

      <section className="report-hero">
        <h1>{report.title}</h1>
        <div className="meta">
          {report.date} &middot; Generated {report.generated_at}
        </div>
        <div className="header-badges">
          <CategoryBadge report={report} />
          <TagList tags={report.tags} />
        </div>
      </section>

      {report.executive_summary.length > 0 && (
        <section className="summary-box">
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

      {report.markets.length > 0 && <MarketTable markets={report.markets} />}

      {report.format === "markdown" ? (
        <MarkdownRenderer markdown={report.markdown} theme={theme} />
      ) : (
        <LegacyJsonReport sections={report.sections} theme={theme} />
      )}

      {report.notes.length > 0 && (
        <section className="topic-section">
          <h2>Source Status &amp; Notes</h2>
          <ul className="notes-list">
            {report.notes.map((note, idx) => (
              <li key={idx}>
                <InlineText text={note} />
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
