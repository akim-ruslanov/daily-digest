import { useEffect, useState } from "react";
import { Code2, Eye } from "lucide-react";
import type { ThemeMode } from "../hooks/useTheme";
import { renderMermaidSvg } from "../lib/mermaid";
import type { DiagramComment } from "../types";
import { InlineText } from "./InlineText";

interface MermaidBlockProps {
  source: string;
  title?: string;
  kind?: "mermaid" | "ascii";
  comments?: DiagramComment[];
  theme: ThemeMode;
  anchorId?: string;
}

export function MermaidBlock({
  source,
  title = "Diagram",
  kind = "mermaid",
  comments = [],
  theme,
  anchorId,
}: MermaidBlockProps) {
  const [svg, setSvg] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [showSource, setShowSource] = useState(false);

  useEffect(() => {
    if (kind !== "mermaid") return;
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
  }, [source, kind, theme]);

  return (
    <figure className="diagram-window" id={anchorId}>
      <div className="diagram-header">
        <div className="diagram-title-wrap">
          <span className="diagram-icon" aria-hidden="true">
            &#9672;
          </span>
          <figcaption className="diagram-title">{title}</figcaption>
        </div>
        <div className="diagram-meta">
          <span className="diagram-pill">{kind === "mermaid" ? "Mermaid Diagram" : "Architecture Diagram"}</span>
          {comments.length > 0 && (
            <span className="diagram-pill ide-pill-ptr">
              {comments.length} comment{comments.length === 1 ? "" : "s"}
            </span>
          )}
          {kind === "mermaid" && (
            <button
              type="button"
              className="ide-copy-btn"
              onClick={() => setShowSource((v) => !v)}
              title={showSource ? "Show diagram" : "View Mermaid source"}
            >
              {showSource ? <Eye size={13} /> : <Code2 size={13} />}
              <span>{showSource ? "Diagram" : "Source"}</span>
            </button>
          )}
        </div>
      </div>

      <div className={`diagram-canvas diagram-canvas-${kind}`}>
        {kind === "ascii" || showSource ? (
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

      {comments.length > 0 && (
        <div className="diagram-comments">
          <div className="diagram-comments-title">Walkthrough Comments</div>
          <div className="diagram-comments-grid">
            {comments.map((c, idx) => (
              <div key={idx} className={`diagram-comment-card tone-${c.kind}`}>
                <div className="dc-head">
                  <span className="dc-pin">{idx + 1}</span>
                  {c.label && <span className="dc-label">{c.label}</span>}
                </div>
                <div className="dc-text">
                  <InlineText text={c.text} />
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </figure>
  );
}
