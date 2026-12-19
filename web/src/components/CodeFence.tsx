import React, { useEffect, useMemo, useState } from "react";
import { Check, Copy } from "lucide-react";
import type { ThemeMode } from "../hooks/useTheme";
import { highlightCodeLines, type HighlightToken } from "../lib/shiki";
import type { AnnotationKind, CodeAnnotation } from "../types";
import { InlineText } from "./InlineText";

interface CodeFenceProps {
  code: string;
  language?: string;
  title?: string;
  startLine?: number;
  highlightLines?: Set<number>;
  annotations?: CodeAnnotation[];
  theme: ThemeMode;
  anchorId?: string;
}

export function parseCodeMeta(meta?: string): {
  title?: string;
  startLine: number;
  highlightLines: Set<number>;
} {
  const highlightLines = new Set<number>();
  if (!meta) return { startLine: 1, highlightLines };

  const titleMatch = meta.match(/(?:title|file)=["']([^"']+)["']/) ?? meta.match(/(?:title|file)=(\S+)/);
  const startMatch = meta.match(/(?:start|start_line)=(\d+)/);
  const hlMatch = meta.match(/highlight=\{?([0-9,-]+)\}?/) ?? meta.match(/\{([0-9,-]+)\}/);

  if (hlMatch) {
    for (const part of hlMatch[1].split(",")) {
      const range = part.split("-").map((n) => Number.parseInt(n.trim(), 10));
      if (range.length === 1 && !Number.isNaN(range[0])) {
        highlightLines.add(range[0]);
      } else if (range.length === 2 && !Number.isNaN(range[0]) && !Number.isNaN(range[1])) {
        for (let ln = range[0]; ln <= range[1]; ln++) {
          highlightLines.add(ln);
        }
      }
    }
  }

  return {
    title: titleMatch?.[1],
    startLine: startMatch ? Math.max(1, Number.parseInt(startMatch[1], 10)) : 1,
    highlightLines,
  };
}

export function CodeFence({
  code,
  language = "",
  title,
  startLine = 1,
  highlightLines,
  annotations = [],
  theme,
  anchorId,
}: CodeFenceProps) {
  const cleanCode = useMemo(() => code.replace(/\n$/, ""), [code]);
  const rawLines = useMemo(() => cleanCode.split("\n"), [cleanCode]);
  const [tokenLines, setTokenLines] = useState<HighlightToken[][] | null>(null);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    let cancelled = false;
    highlightCodeLines(cleanCode, language, theme).then((lines) => {
      if (!cancelled) setTokenLines(lines);
    });
    return () => {
      cancelled = true;
    };
  }, [cleanCode, language, theme]);

  const { lineKind, linePins, afterLine, dangling } = useMemo(() => {
    const lKind = new Map<number, AnnotationKind>();
    const lPins = new Map<number, number[]>();
    const after = new Map<number, Array<{ idx: number; ann: CodeAnnotation }>>();
    const extra: Array<{ idx: number; ann: CodeAnnotation }> = [];
    const lastLine = startLine + rawLines.length - 1;

    annotations.forEach((ann, i) => {
      const idx = i + 1;
      const effEnd = ann.end_line ?? ann.line;
      for (let ln = ann.line; ln <= effEnd; ln++) {
        if (!lKind.has(ln)) lKind.set(ln, ann.kind);
      }
      const existing = lPins.get(ann.line) ?? [];
      existing.push(idx);
      lPins.set(ann.line, existing);

      if (effEnd >= startLine && effEnd <= lastLine) {
        const list = after.get(effEnd) ?? [];
        list.push({ idx, ann });
        after.set(effEnd, list);
      } else {
        extra.push({ idx, ann });
      }
    });

    return { lineKind: lKind, linePins: lPins, afterLine: after, dangling: extra };
  }, [annotations, rawLines.length, startLine]);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(cleanCode);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      // Clipboard blocked in non-HTTPS contexts
    }
  };

  const lastLine = startLine + rawLines.length - 1;
  const rangeText = rawLines.length > 1 ? `L${startLine}–L${lastLine}` : `L${startLine}`;

  const renderAnnotationRow = (ann: CodeAnnotation, idx: number) => {
    const effEnd = ann.end_line ?? ann.line;
    const lineRef = effEnd === ann.line ? `L${ann.line}` : `L${ann.line}–${effEnd}`;
    return (
      <tr key={`ann-${idx}-${ann.line}`}>
        <td className="code-gutter" aria-hidden="true">
          &#8627;
        </td>
        <td className="ann-cell">
          <div className={`ann-card tone-${ann.kind}`}>
            <span className="ann-pin">{idx}</span>
            <span className="ann-lines">{lineRef}</span>
            {ann.label && <span className="ann-label">{ann.label}</span>}
            <span className="ann-text">
              <InlineText text={ann.text} />
            </span>
          </div>
        </td>
      </tr>
    );
  };

  return (
    <div className="ide-window" id={anchorId}>
      <div className="ide-header">
        <div className="ide-file">
          <span className="ide-dots" aria-hidden="true">
            <span />
            <span />
            <span />
          </span>
          <span className="ide-filename">{title || (language ? language.toUpperCase() : "Code")}</span>
        </div>
        <div className="ide-meta">
          {title && <span className="ide-pill">{rangeText}</span>}
          {language && <span className="ide-pill">{language}</span>}
          {annotations.length > 0 && (
            <span className="ide-pill ide-pill-ptr">
              {annotations.length} pointer{annotations.length === 1 ? "" : "s"}
            </span>
          )}
          <button
            type="button"
            className="ide-copy-btn"
            onClick={handleCopy}
            title="Copy code"
            aria-label="Copy code"
          >
            {copied ? <Check size={13} /> : <Copy size={13} />}
            <span>{copied ? "Copied" : "Copy"}</span>
          </button>
        </div>
      </div>

      <div className="ide-body">
        <table className="code-table">
          <tbody>
            {rawLines.map((rawLine, offset) => {
              const lineno = startLine + offset;
              const annKind = lineKind.get(lineno);
              const isHighlighted = highlightLines?.has(lineno);
              const rowCls = annKind
                ? `code-row is-annotated is-ann-${annKind}`
                : isHighlighted
                  ? "code-row is-annotated is-ann-info"
                  : "code-row";
              const pins = linePins.get(lineno) ?? [];
              const tokens = tokenLines?.[offset];

              return (
                <React.Fragment key={lineno}>
                  <tr className={rowCls}>
                    <td className="code-gutter">
                      {pins.map((p) => (
                        <span key={p} className="gutter-pin">
                          {p}
                        </span>
                      ))}
                      <span className="line-num">{lineno}</span>
                    </td>
                    <td className="code-text">
                      <code>
                        {tokens
                          ? tokens.map((tok, ti) => (
                              <span
                                key={ti}
                                style={{
                                  color: tok.color,
                                  fontStyle: tok.fontStyle === 1 ? "italic" : undefined,
                                  fontWeight: tok.fontStyle === 2 ? 600 : undefined,
                                }}
                              >
                                {tok.content}
                              </span>
                            ))
                          : rawLine || " "}
                      </code>
                    </td>
                  </tr>
                  {(afterLine.get(lineno) ?? []).map(({ idx, ann }) => renderAnnotationRow(ann, idx))}
                </React.Fragment>
              );
            })}
            {dangling.map(({ idx, ann }) => renderAnnotationRow(ann, idx))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
