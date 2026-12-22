import { useEffect, useState } from "react";
import { Code2, Eye } from "lucide-react";
import type { ThemeMode } from "../hooks/useTheme";
import { renderMermaidSvg } from "../lib/mermaid";

interface MermaidBlockProps {
  source: string;
  title?: string;
  theme: ThemeMode;
}

export function MermaidBlock({ source, title = "Diagram", theme }: MermaidBlockProps) {
  const [svg, setSvg] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [showSource, setShowSource] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setError(null);

    renderMermaidSvg(source, theme)
      .then((rendered) => {
        if (!cancelled) setSvg(rendered);
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof Error ? err.message : String(err));
      });

    return () => {
      cancelled = true;
    };
  }, [source, theme]);

  return (
    <figure className="diagram-window">
      <div className="diagram-header">
        <div className="diagram-title-wrap">
          <span className="diagram-icon" aria-hidden="true">
            &#9672;
          </span>
          <figcaption className="diagram-title">{title}</figcaption>
        </div>
        <div className="diagram-meta">
          <span className="diagram-pill">Mermaid Diagram</span>
          <button
            type="button"
            className="ide-copy-btn"
            onClick={() => setShowSource((v) => !v)}
            title={showSource ? "Show diagram" : "View Mermaid source"}
          >
            {showSource ? <Eye size={13} /> : <Code2 size={13} />}
            <span>{showSource ? "Diagram" : "Source"}</span>
          </button>
        </div>
      </div>

      <div className="diagram-canvas">
        {showSource ? (
          <pre className="diagram-ascii">{source}</pre>
        ) : error ? (
          <div className="render-error">
            <strong>Diagram render error:</strong> {error}
            <pre className="diagram-ascii">{source}</pre>
          </div>
        ) : svg ? (
          <div className="mermaid-svg" dangerouslySetInnerHTML={{ __html: svg }} />
        ) : (
          <div className="meta">Rendering diagram&hellip;</div>
        )}
      </div>
    </figure>
  );
}
