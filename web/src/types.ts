export type ReportKind = "daily" | "one-off";
export type ReportFormat = "markdown" | "json";
export type SourceType = "user" | "agent";
export type AnnotationKind = "info" | "tip" | "important" | "warn";

export interface MarketMovement {
  symbol: string;
  name: string;
  price: string;
  currency: string;
  change_pct: string;
  five_day_change_pct: string;
  note: string;
  url: string | null;
}

export interface CodeAnnotation {
  line: number;
  end_line: number | null;
  label: string;
  kind: AnnotationKind;
  text: string;
}

export interface CodeBlockData {
  file: string;
  code: string;
  language: string;
  start_line: number;
  annotations: CodeAnnotation[];
}

export interface DiagramComment {
  label: string;
  kind: AnnotationKind;
  text: string;
}

export interface DiagramBlockData {
  title: string;
  source: string;
  kind: "mermaid" | "ascii";
  comments: DiagramComment[];
}

export interface LegacyReportItem {
  title: string;
  summary: string;
  source_type: SourceType;
  source_name: string;
  url: string | null;
  published: string;
  bullets: string[];
  diagrams: DiagramBlockData[];
  code_blocks: CodeBlockData[];
}

export interface LegacyReportSection {
  name: string;
  items: LegacyReportItem[];
}

export interface ReportSummary {
  stem: string;
  date: string;
  slug: string;
  kind: ReportKind;
  format: ReportFormat;
  title: string;
  generated_at: string;
  summary: string;
  tags: string[];
  category_label: string;
  has_code_blocks: boolean;
  has_diagrams: boolean;
  has_charts: boolean;
}

interface ReportDetailBase extends Omit<ReportSummary, "format"> {
  executive_summary: string[];
  markets: MarketMovement[];
  notes: string[];
  market_status?: string;
  generated_by?: string;
}

export type ReportDetail =
  | (ReportDetailBase & { format: "markdown"; markdown: string })
  | (ReportDetailBase & { format: "json"; sections: LegacyReportSection[] });

export interface ReportsListResponse {
  config: {
    title: string;
    timezone: string;
  };
  updated_at: string;
  counts: {
    total: number;
    daily: number;
    one_off: number;
  };
  latest_stem: string | null;
  reports: ReportSummary[];
}
