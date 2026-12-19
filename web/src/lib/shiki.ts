import type { HighlighterCore, LanguageRegistration, ThemeRegistrationAny } from "shiki/core";
import type { ThemeMode } from "../hooks/useTheme";

export interface HighlightToken {
  content: string;
  color?: string;
  fontStyle?: number;
}

type LangLoader = () => Promise<{ default: LanguageRegistration[] }>;

const LANG_LOADERS: Record<string, LangLoader> = {
  python: () => import("@shikijs/langs/python"),
  typescript: () => import("@shikijs/langs/typescript"),
  tsx: () => import("@shikijs/langs/tsx"),
  javascript: () => import("@shikijs/langs/javascript"),
  jsx: () => import("@shikijs/langs/jsx"),
  bash: () => import("@shikijs/langs/bash"),
  dockerfile: () => import("@shikijs/langs/dockerfile"),
  yaml: () => import("@shikijs/langs/yaml"),
  toml: () => import("@shikijs/langs/toml"),
  ini: () => import("@shikijs/langs/ini"),
  json: () => import("@shikijs/langs/json"),
  sql: () => import("@shikijs/langs/sql"),
  rust: () => import("@shikijs/langs/rust"),
  go: () => import("@shikijs/langs/go"),
  c: () => import("@shikijs/langs/c"),
  cpp: () => import("@shikijs/langs/cpp"),
  java: () => import("@shikijs/langs/java"),
  csharp: () => import("@shikijs/langs/csharp"),
  html: () => import("@shikijs/langs/html"),
  css: () => import("@shikijs/langs/css"),
  markdown: () => import("@shikijs/langs/markdown"),
  diff: () => import("@shikijs/langs/diff"),
  nginx: () => import("@shikijs/langs/nginx"),
  graphql: () => import("@shikijs/langs/graphql"),
  xml: () => import("@shikijs/langs/xml"),
  swift: () => import("@shikijs/langs/swift"),
  kotlin: () => import("@shikijs/langs/kotlin"),
  ruby: () => import("@shikijs/langs/ruby"),
  php: () => import("@shikijs/langs/php"),
};

const LANG_ALIASES: Record<string, string> = {
  py: "python",
  js: "javascript",
  mjs: "javascript",
  cjs: "javascript",
  ts: "typescript",
  mts: "typescript",
  sh: "bash",
  shell: "bash",
  zsh: "bash",
  yml: "yaml",
  docker: "dockerfile",
  systemd: "ini",
  env: "ini",
  conf: "ini",
  md: "markdown",
  jsonc: "json",
  rs: "rust",
  golang: "go",
  cs: "csharp",
  "c++": "cpp",
  gql: "graphql",
  rb: "ruby",
  kt: "kotlin",
  plain: "text",
  txt: "text",
  ascii: "text",
  "": "text",
};

export function normalizeLang(raw?: string): string {
  const cleaned = (raw ?? "").trim().toLowerCase();
  return LANG_ALIASES[cleaned] ?? cleaned;
}

let highlighterPromise: Promise<HighlighterCore> | null = null;
const loadedLangs = new Set<string>();

async function getHighlighter(): Promise<HighlighterCore> {
  if (!highlighterPromise) {
    highlighterPromise = (async () => {
      const [{ createHighlighterCore }, { createJavaScriptRegexEngine }, lightMod, darkMod] =
        await Promise.all([
          import("shiki/core"),
          import("shiki/engine/javascript"),
          import("@shikijs/themes/github-light"),
          import("@shikijs/themes/github-dark-dimmed"),
        ]);

      return createHighlighterCore({
        themes: [
          lightMod.default as ThemeRegistrationAny,
          darkMod.default as ThemeRegistrationAny,
        ],
        langs: [],
        engine: createJavaScriptRegexEngine(),
      });
    })();
  }
  return highlighterPromise;
}

export async function highlightCodeLines(
  code: string,
  rawLanguage: string,
  theme: ThemeMode
): Promise<HighlightToken[][]> {
  const lang = normalizeLang(rawLanguage);
  const loader = LANG_LOADERS[lang];
  if (!loader) {
    return code.split("\n").map((line) => [{ content: line }]);
  }

  try {
    const highlighter = await getHighlighter();
    if (!loadedLangs.has(lang)) {
      const mod = await loader();
      await highlighter.loadLanguage(mod.default);
      loadedLangs.add(lang);
    }
    const shikiTheme = theme === "dark" ? "github-dark-dimmed" : "github-light";
    const result = highlighter.codeToTokens(code, {
      lang,
      theme: shikiTheme,
    });
    return result.tokens.map((line) =>
      line.map((tok) => ({
        content: tok.content,
        color: tok.color,
        fontStyle: tok.fontStyle,
      }))
    );
  } catch {
    return code.split("\n").map((line) => [{ content: line }]);
  }
}
