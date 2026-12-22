import React from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { AlertCircle, AlertTriangle, Flame, Info, Lightbulb } from "lucide-react";
import type { ThemeMode } from "../hooks/useTheme";
import { CodeFence, parseCodeMeta } from "./CodeFence";
import { MarketTable, normalizeMarkets } from "./MarketTable";
import { MermaidBlock } from "./MermaidBlock";
import { VegaChart } from "./VegaChart";

type AlertType = "NOTE" | "TIP" | "IMPORTANT" | "WARNING" | "CAUTION";

const ALERT_CONFIG: Record<AlertType, { label: string; tone: string; Icon: typeof Info }> = {
  NOTE: { label: "Note", tone: "tone-info", Icon: Info },
  TIP: { label: "Tip", tone: "tone-tip", Icon: Lightbulb },
  IMPORTANT: { label: "Important", tone: "tone-important", Icon: AlertCircle },
  WARNING: { label: "Warning", tone: "tone-warn", Icon: AlertTriangle },
  CAUTION: { label: "Caution", tone: "tone-danger", Icon: Flame },
};

const CHART_LANGS = new Set(["vega-lite", "vegalite", "vega", "chart"]);

export function slugify(text: string): string {
  return text
    .toLowerCase()
    .replace(/[^a-z0-9\s-]/g, "")
    .trim()
    .replace(/\s+/g, "-")
    .slice(0, 64);
}

export interface MarkdownSectionLink {
  id: string;
  title: string;
}

/** Extract top-level `##` headings from Markdown while ignoring fenced code blocks. */
export function extractMarkdownSections(markdown: string): MarkdownSectionLink[] {
  const sections: MarkdownSectionLink[] = [];
  let fenceChar = "";
  let fenceLen = 0;

  for (const line of markdown.split(/\r?\n/)) {
    if (fenceChar) {
      const trimmed = line.trim();
      if (
        trimmed.length >= fenceLen &&
        trimmed[0] === fenceChar &&
        [...trimmed].every((ch) => ch === fenceChar)
      ) {
        fenceChar = "";
        fenceLen = 0;
      }
      continue;
    }

    const fenceOpen = /^ {0,3}(`{3,}|~{3,})/.exec(line);
    if (fenceOpen) {
      fenceChar = fenceOpen[1][0];
      fenceLen = fenceOpen[1].length;
      continue;
    }

    const h2 = /^##\s+(.+?)\s*$/.exec(line.trim());
    if (h2) {
      const title = h2[1]
        .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
        .replace(/[`*_]/g, "")
        .trim();
      const id = slugify(title);
      if (title && id) {
        sections.push({ id, title });
      }
    }
  }
  return sections;
}

function extractText(node: React.ReactNode): string {
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (Array.isArray(node)) return node.map(extractText).join("");
  if (React.isValidElement(node)) {
    return extractText((node.props as { children?: React.ReactNode }).children);
  }
  return "";
}

function extractFenceMeta(node: unknown): string {
  if (!node || typeof node !== "object") return "";
  const rec = node as { data?: { meta?: unknown }; properties?: { metastring?: unknown } };
  if (typeof rec.data?.meta === "string") return rec.data.meta;
  if (typeof rec.properties?.metastring === "string") return rec.properties.metastring;
  return "";
}

function extractAlertFromBlockquote(children: React.ReactNode): {
  type: AlertType;
  body: React.ReactNode;
} | null {
  const childArray = React.Children.toArray(children).filter(
    (c) => !(typeof c === "string" && c.trim() === "")
  );
  if (!childArray.length) return null;

  const first = childArray[0];
  if (!React.isValidElement(first)) return null;
  const inner = React.Children.toArray((first.props as { children?: React.ReactNode }).children);
  if (!inner.length || typeof inner[0] !== "string") return null;

  const match = inner[0].match(/^\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\](?:\s*\n?|\s+)(.*)$/s);
  if (!match) return null;

  const restInner = [match[2], ...inner.slice(1)].filter((item) => item !== "");
  const newFirst = restInner.length > 0 ? React.cloneElement(first, undefined, ...restInner) : null;

  return {
    type: match[1] as AlertType,
    body: (
      <>
        {newFirst}
        {childArray.slice(1)}
      </>
    ),
  };
}

export function MarkdownRenderer({ markdown, theme }: { markdown: string; theme: ThemeMode }) {
  return (
    <div className="markdown-body">
      <Markdown
        remarkPlugins={[remarkGfm]}
        components={{
          pre({ children }) {
            return <>{children}</>;
          },
          code({ className, children, node }) {
            const rawCode = String(children ?? "").replace(/\n$/, "");
            const langMatch = /language-([^\s]+)/.exec(className ?? "");
            const isBlock = Boolean(langMatch) || rawCode.includes("\n");

            if (!isBlock) {
              const label = rawCode.trim();
              if (label === "User Source") {
                return <span className="badge badge-user provenance-pill">User Source</span>;
              }
              if (label === "Agent Discovered") {
                return <span className="badge badge-agent provenance-pill">Agent Discovered</span>;
              }
              return <code className="inline-code">{children}</code>;
            }

            const lang = (langMatch?.[1] ?? "").toLowerCase();
            const meta = parseCodeMeta(extractFenceMeta(node));

            if (lang === "mermaid") {
              return (
                <MermaidBlock
                  source={rawCode}
                  title={meta.title ?? "Diagram"}
                  kind="mermaid"
                  theme={theme}
                />
              );
            }

            if (CHART_LANGS.has(lang)) {
              return <VegaChart specText={rawCode} title={meta.title} theme={theme} />;
            }

            if (lang === "markets") {
              try {
                const markets = normalizeMarkets(JSON.parse(rawCode));
                if (markets.length > 0) return <MarketTable markets={markets} embedded />;
              } catch {
                // Fall through to code fence so malformed JSON stays visible
              }
            }

            return (
              <CodeFence
                code={rawCode}
                language={lang}
                title={meta.title}
                startLine={meta.startLine}
                highlightLines={meta.highlightLines}
                theme={theme}
              />
            );
          },
          blockquote({ children }) {
            const alert = extractAlertFromBlockquote(children);
            if (alert) {
              const { label, tone, Icon } = ALERT_CONFIG[alert.type];
              return (
                <div className={`callout ${tone}`} role="note">
                  <div className="callout-title">
                    <Icon size={15} />
                    <span>{label}</span>
                  </div>
                  <div className="callout-body">{alert.body}</div>
                </div>
              );
            }
            return <blockquote>{children}</blockquote>;
          },
          table({ children }) {
            return (
              <div className="table-wrap md-table-wrap">
                <table className="md-table">{children}</table>
              </div>
            );
          },
          a({ href, children }) {
            const isExternal = Boolean(href && /^https?:\/\//i.test(href));
            return (
              <a
                href={href}
                target={isExternal ? "_blank" : undefined}
                rel={isExternal ? "noopener noreferrer" : undefined}
              >
                {children}
              </a>
            );
          },
          h2({ children }) {
            return <h2 id={slugify(extractText(children))}>{children}</h2>;
          },
          h3({ children }) {
            return <h3 id={slugify(extractText(children))}>{children}</h3>;
          },
        }}
      >
        {markdown}
      </Markdown>
    </div>
  );
}
