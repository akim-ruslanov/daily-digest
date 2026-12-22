import { useEffect, useMemo, useState } from "react";
import { Check, Copy } from "lucide-react";
import type { ThemeMode } from "../hooks/useTheme";
import { highlightCodeLines, type HighlightToken } from "../lib/shiki";

interface CodeFenceProps {
  code: string;
  language?: string;
  title?: string;
  startLine?: number;
  highlightLines?: Set<number>;
  theme: ThemeMode;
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
  theme,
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

  return (
    <div className="ide-window">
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
              const isHighlighted = highlightLines?.has(lineno);
              const tokens = tokenLines?.[offset];

              return (
                <tr key={lineno} className={isHighlighted ? "code-row is-annotated" : "code-row"}>
                  <td className="code-gutter">{lineno}</td>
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
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
