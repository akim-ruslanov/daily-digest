import type { ThemeMode } from "../hooks/useTheme";

let renderQueue: Promise<unknown> = Promise.resolve();
let activeTheme: ThemeMode | null = null;
let renderSeq = 0;

/**
 * Serialize Mermaid initialization & rendering through one queue so concurrent
 * diagrams on the same page never race on Mermaid's global theme state or IDs.
 */
export function renderMermaidSvg(source: string, theme: ThemeMode): Promise<string> {
  const job = renderQueue.then(async () => {
    const mermaid = (await import("mermaid")).default;
    if (activeTheme !== theme) {
      mermaid.initialize({
        startOnLoad: false,
        theme: theme === "dark" ? "dark" : "neutral",
        securityLevel: "strict",
        flowchart: { htmlLabels: true, curve: "basis" },
        sequence: { useMaxWidth: true, showSequenceNumbers: true },
      });
      activeTheme = theme;
    }
    renderSeq += 1;
    const { svg } = await mermaid.render(`mmd-${renderSeq}`, source.trim());
    return svg;
  });

  // Keep queue alive even if one diagram has invalid syntax
  renderQueue = job.catch(() => undefined);
  return job;
}
