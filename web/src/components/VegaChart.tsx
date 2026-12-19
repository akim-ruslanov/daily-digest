import { useEffect, useMemo, useRef, useState } from "react";
import { BarChart3, Code2, Eye } from "lucide-react";
import type { VisualizationSpec } from "vega-embed";
import type { ThemeMode } from "../hooks/useTheme";

interface VegaChartProps {
  specText: string;
  title?: string;
  theme: ThemeMode;
  anchorId?: string;
}

function buildThemedSpec(
  raw: Record<string, unknown>,
  resolvedTitle: string,
  theme: ThemeMode
): VisualizationSpec {
  const isDark = theme === "dark";
  const textColor = isDark ? "#e2e8f0" : "#1e293b";
  const mutedColor = isDark ? "#94a3b8" : "#64748b";
  const gridColor = isDark ? "#1e293b" : "#e2e8f0";

  const specCopy: Record<string, unknown> = { ...raw };
  if (!("width" in specCopy) && !("hconcat" in specCopy) && !("concat" in specCopy) && !("facet" in specCopy)) {
    specCopy.width = "container";
  }
  if (typeof specCopy.title === "string" && specCopy.title === resolvedTitle) {
    delete specCopy.title;
  }

  const userConfig =
    specCopy.config && typeof specCopy.config === "object"
      ? (specCopy.config as Record<string, unknown>)
      : {};

  specCopy.config = {
    background: "transparent",
    view: { stroke: "transparent" },
    axis: {
      labelColor: mutedColor,
      titleColor: textColor,
      gridColor,
      domainColor: gridColor,
      tickColor: gridColor,
      labelFont: "-apple-system, BlinkMacSystemFont, Segoe UI, Inter, sans-serif",
      titleFont: "-apple-system, BlinkMacSystemFont, Segoe UI, Inter, sans-serif",
    },
    legend: { labelColor: textColor, titleColor: textColor },
    title: { color: textColor },
    header: { labelColor: textColor, titleColor: textColor },
    ...userConfig,
  };

  return specCopy as VisualizationSpec;
}

export function VegaChart({ specText, title, theme, anchorId }: VegaChartProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const [error, setError] = useState<string | null>(null);
  const [showSource, setShowSource] = useState(false);

  const parsed = useMemo(() => {
    try {
      const obj: unknown = JSON.parse(specText);
      if (!obj || typeof obj !== "object" || Array.isArray(obj)) {
        return { spec: null, parseError: "Vega-Lite spec must be a JSON object." };
      }
      return { spec: obj as Record<string, unknown>, parseError: null };
    } catch (err) {
      return {
        spec: null,
        parseError: err instanceof Error ? err.message : "Invalid JSON in chart block.",
      };
    }
  }, [specText]);

  const resolvedTitle = useMemo(() => {
    if (title) return title;
    const rawTitle = parsed.spec?.title;
    if (typeof rawTitle === "string") return rawTitle;
    if (rawTitle && typeof rawTitle === "object" && "text" in rawTitle) {
      return String((rawTitle as { text: unknown }).text);
    }
    return "Interactive Chart";
  }, [title, parsed.spec]);

  useEffect(() => {
    if (!parsed.spec || showSource || !containerRef.current) return;
    let cancelled = false;
    let finalize: (() => void) | undefined;
    setError(null);

    const spec = buildThemedSpec(parsed.spec, resolvedTitle, theme);

    import("vega-embed")
      .then(async (mod) => {
        if (cancelled || !containerRef.current) return;
        const result = await mod.default(containerRef.current, spec, {
          renderer: "svg",
          actions: { export: true, source: false, compiled: false, editor: false },
          theme: theme === "dark" ? "dark" : undefined,
        });
        finalize = () => result.finalize();
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof Error ? err.message : String(err));
      });

    return () => {
      cancelled = true;
      finalize?.();
    };
  }, [parsed.spec, theme, showSource, resolvedTitle]);

  const activeError = parsed.parseError ?? error;

  return (
    <figure className="chart-window" id={anchorId}>
      <div className="diagram-header">
        <div className="diagram-title-wrap">
          <BarChart3 size={15} className="chart-icon" />
          <figcaption className="diagram-title">{resolvedTitle}</figcaption>
        </div>
        <div className="diagram-meta">
          <span className="diagram-pill chart-pill">Vega-Lite</span>
          <button
            type="button"
            className="ide-copy-btn"
            onClick={() => setShowSource((v) => !v)}
            title={showSource ? "Show chart" : "View Vega-Lite JSON"}
          >
            {showSource ? <Eye size={13} /> : <Code2 size={13} />}
            <span>{showSource ? "Chart" : "Spec"}</span>
          </button>
        </div>
      </div>

      <div className="chart-canvas">
        {showSource ? (
          <pre className="diagram-ascii">{specText}</pre>
        ) : activeError ? (
          <div className="render-error">
            <strong>Chart render error:</strong> {activeError}
            <pre className="diagram-ascii">{specText}</pre>
          </div>
        ) : (
          <div ref={containerRef} className="vega-mount" />
        )}
      </div>
    </figure>
  );
}
