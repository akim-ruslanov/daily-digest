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
      const isDark = theme === "dark";
      mermaid.initialize({
        startOnLoad: false,
        theme: "base",
        themeVariables: isDark
          ? {
              darkMode: true,
              background: "#1a1a1a",
              primaryColor: "#252420",
              primaryTextColor: "#f0ede6",
              primaryBorderColor: "#6ca0c8",
              lineColor: "#8e8a82",
              secondaryColor: "#20201d",
              tertiaryColor: "#171715",
              noteBkgColor: "#26231d",
              noteTextColor: "#f0ede6",
              noteBorderColor: "#5a564e",
              fontFamily: '"Libre Franklin", -apple-system, BlinkMacSystemFont, sans-serif',
            }
          : {
              darkMode: false,
              background: "#ffffff",
              primaryColor: "#f4f1ea",
              primaryTextColor: "#121212",
              primaryBorderColor: "#326891",
              lineColor: "#5a5a5a",
              secondaryColor: "#faf8f4",
              tertiaryColor: "#f0ece3",
              noteBkgColor: "#faf6ec",
              noteTextColor: "#121212",
              noteBorderColor: "#c9c3b6",
              fontFamily: '"Libre Franklin", -apple-system, BlinkMacSystemFont, sans-serif',
            },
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
