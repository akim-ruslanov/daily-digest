import { useMemo } from "react";
import type { ThemeMode } from "../hooks/useTheme";
import type { LegacyReportSection } from "../types";
import { CodeFence } from "./CodeFence";
import { InlineText } from "./InlineText";
import { MermaidBlock } from "./MermaidBlock";

interface JumpLink {
  anchorId: string;
  label: string;
  range: string;
  isDiagram: boolean;
}

export function LegacyJsonReport({
  sections,
  theme,
}: {
  sections: LegacyReportSection[];
  theme: ThemeMode;
}) {
  const { jumpLinks, itemVisualIds } = useMemo(() => {
    const links: JumpLink[] = [];
    const ids = new Map<string, string>();
    let counter = 0;

    sections.forEach((sec, sIdx) => {
      sec.items.forEach((item, iIdx) => {
        item.diagrams.forEach((diag, dIdx) => {
          counter += 1;
          const aid = `diagram-${counter}`;
          ids.set(`d-${sIdx}-${iIdx}-${dIdx}`, aid);
          links.push({ anchorId: aid, label: diag.title, range: "diagram", isDiagram: true });
        });
        item.code_blocks.forEach((cb, cIdx) => {
          counter += 1;
          const aid = `code-block-${counter}`;
          const lineCount = cb.code.split("\n").length;
          const endLn = cb.start_line + lineCount - 1;
          const range = lineCount > 1 ? `L${cb.start_line}-${endLn}` : `L${cb.start_line}`;
          ids.set(`c-${sIdx}-${iIdx}-${cIdx}`, aid);
          links.push({ anchorId: aid, label: cb.file, range, isDiagram: false });
        });
      });
    });

    return { jumpLinks: links, itemVisualIds: ids };
  }, [sections]);

  const hasDiagLinks = jumpLinks.some((l) => l.isDiagram);

  return (
    <>
      {jumpLinks.length > 0 && (
        <nav className="code-explorer" aria-label="Walkthrough Files and Diagrams">
          <div className="code-explorer-title">
            {hasDiagLinks
              ? "Walkthrough Explorer · Jump to Diagram or File"
              : "Code Explorer · Jump to File"}
          </div>
          <div className="file-pill-list">
            {jumpLinks.map((link) => (
              <a key={link.anchorId} className="file-pill" href={`#${link.anchorId}`}>
                {link.isDiagram && <span aria-hidden="true">&#9672;</span>}
                <span>{link.label}</span>
                <span className="file-pill-range">{link.range}</span>
              </a>
            ))}
          </div>
        </nav>
      )}

      {sections.map((section, sIdx) => (
        <section key={`${sIdx}-${section.name}`} className="topic-section">
          <h2>{section.name}</h2>
          {section.items.length === 0 ? (
            <p className="meta">No new items in this section.</p>
          ) : (
            section.items.map((item, iIdx) => {
              const hasVisuals = item.diagrams.length > 0 || item.code_blocks.length > 0;
              const badgeCls = item.source_type === "user" ? "badge-user" : "badge-agent";
              const badgeLabel = item.source_type === "user" ? "User Source" : "Agent Discovered";

              return (
                <article
                  key={`${iIdx}-${item.title}`}
                  className={hasVisuals ? "card card-code" : "card"}
                >
                  <div className="card-header">
                    <h3>
                      {item.url ? (
                        <a href={item.url} target="_blank" rel="noopener noreferrer">
                          {item.title}
                        </a>
                      ) : (
                        item.title
                      )}
                    </h3>
                    <span className={`badge ${badgeCls}`}>{badgeLabel}</span>
                  </div>

                  <p>
                    <InlineText text={item.summary} />
                  </p>

                  {item.bullets.length > 0 && (
                    <ul className="item-bullets">
                      {item.bullets.map((b, bIdx) => (
                        <li key={bIdx}>
                          <InlineText text={b} />
                        </li>
                      ))}
                    </ul>
                  )}

                  {item.diagrams.map((diag, dIdx) => (
                    <MermaidBlock
                      key={dIdx}
                      source={diag.source}
                      title={diag.title}
                      kind={diag.kind}
                      comments={diag.comments}
                      theme={theme}
                      anchorId={itemVisualIds.get(`d-${sIdx}-${iIdx}-${dIdx}`)}
                    />
                  ))}

                  {item.code_blocks.map((cb, cIdx) => (
                    <CodeFence
                      key={cIdx}
                      code={cb.code}
                      language={cb.language}
                      title={cb.file}
                      startLine={cb.start_line}
                      annotations={cb.annotations}
                      theme={theme}
                      anchorId={itemVisualIds.get(`c-${sIdx}-${iIdx}-${cIdx}`)}
                    />
                  ))}

                  <div className="meta">
                    Source: {item.source_name}
                    {item.published ? ` · Published ${item.published}` : ""}
                  </div>
                </article>
              );
            })
          )}
        </section>
      ))}
    </>
  );
}
