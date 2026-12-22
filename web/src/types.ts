export type ReportKind = "daily" | "one-off";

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

export interface ReportSummary {
  stem: string;
  date: string;
  slug: string;
  kind: ReportKind;
  title: string;
  generated_at: string;
  summary: string;
  tags: string[];
  category_label: string;
  has_code_blocks: boolean;
  has_diagrams: boolean;
  has_charts: boolean;
}

export interface ReportDetail extends ReportSummary {
  executive_summary: string[];
  markets: MarketMovement[];
  notes: string[];
  markdown: string;
  market_status?: string;
  generated_by?: string;
}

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
