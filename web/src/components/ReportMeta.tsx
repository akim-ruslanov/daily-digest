import { BarChart3, Code2, GitBranch } from "lucide-react";
import type { ReportFormat, ReportKind } from "../types";

const MONTHS = ["Jan.", "Feb.", "Mar.", "Apr.", "May", "June", "July", "Aug.", "Sept.", "Oct.", "Nov.", "Dec."];

/**
 * Format an ISO YYYY-MM-DD date in AP / NYT newspaper style (e.g., "Dec. 19, 2026").
 */
export function formatEditorialDate(isoDate: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(isoDate.trim());
  if (!m) return isoDate;
  const year = Number(m[1]);
  const monthIdx = Number(m[2]) - 1;
  const day = Number(m[3]);
  if (monthIdx < 0 || monthIdx > 11 || Number.isNaN(day)) return isoDate;
  return `${MONTHS[monthIdx]} ${day}, ${year}`;
}

interface ReportFlags {
  kind: ReportKind;
  category_label: string;
  has_charts: boolean;
  has_diagrams: boolean;
  has_code_blocks: boolean;
}

export function CategoryBadge({ report }: { report: ReportFlags }) {
  const cls =
    report.kind === "daily"
      ? "badge-daily"
      : report.has_code_blocks || report.has_diagrams
        ? "badge-walkthrough"
        : "badge-one-off";
  return <span className={`badge ${cls}`}>{report.category_label}</span>;
}

export function CapabilityPills({
  report,
  compact = false,
  format,
}: {
  report: ReportFlags;
  compact?: boolean;
  format?: ReportFormat;
}) {
  const items = [
    { active: report.has_charts, label: "Charts", Icon: BarChart3 },
    { active: report.has_diagrams, label: "Diagrams", Icon: GitBranch },
    { active: report.has_code_blocks, label: "Code", Icon: Code2 },
  ].filter((item) => item.active);

  return (
    <span className={compact ? "archive-caps" : "report-capabilities"}>
      {items.map(({ label, Icon }) => (
        <span
          key={label}
          className={compact ? "cap-mini" : "cap-pill"}
          title={compact ? `Contains ${label.toLowerCase()}` : undefined}
        >
          <Icon size={12} />
          {!compact && <span>{label}</span>}
        </span>
      ))}
      {!compact && format && (
        <span className="cap-pill cap-format">{format === "markdown" ? "Markdown" : "JSON"}</span>
      )}
    </span>
  );
}

export function TagList({
  tags,
  activeTag,
  onSelectTag,
}: {
  tags: string[];
  activeTag?: string | null;
  onSelectTag?: (tag: string) => void;
}) {
  if (!tags.length) return null;

  return (
    <div className="tag-list">
      {tags.map((tag) =>
        onSelectTag ? (
          <button
            key={tag}
            type="button"
            className={activeTag === tag ? "tag-pill is-active" : "tag-pill tag-btn"}
            onClick={() => onSelectTag(tag)}
          >
            {tag}
          </button>
        ) : (
          <span key={tag} className="tag-pill">
            {tag}
          </span>
        )
      )}
    </div>
  );
}
