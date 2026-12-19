# Daily Report Project Rules

This repository generates Markdown briefing reports using `agy` and renders them live via a React/Vite SPA (`web/`, built to `site/`) served by `scripts/serve.py`.

## Core Conventions

1. **Two Report Categories**:
   - **Daily Reports (`kind: daily`)**: Scheduled daily briefings saved to `data/reports/YYYY-MM-DD.md`.
   - **One-Off Reports (`kind: one-off`)**: Ad-hoc code walkthroughs, architecture reviews, and deep dives saved to `data/reports/YYYY-MM-DD-<slug>.md` (lowercase kebab-case slug, optional `tags`). Never save one-off reports to bare `YYYY-MM-DD.md` so scheduled daily runs never overwrite them.
   - *(Legacy `data/reports/*.json` reports remain fully supported for backwards compatibility.)*
2. **Sources**: For daily reports, combine user-provided sources from `config/sources.json` (`stocks`, `feeds`, `urls`, `local_paths`, `topics`) with self-discovered recent primary sources matching `topics` and `agent_discovery` rules.
3. **Attribution & Labeling**:
   - Every news/briefing item MUST link to its `http(s)` source URL (or clearly name the local path/repo) and indicate whether it came from a user-configured source (`User Source`) or self-discovery (`Agent Discovered`).
4. **Deduplication**: For daily reports, check `prior_report` in the `fetch_sources.py` snapshot (loaded from the most recent `daily` report, ignoring one-offs) before writing today's report. Do not repeat previously covered stories unless there is a meaningful update.
5. **Markdown + Fenced-Block Contract**:
   - Write reports as standard GitHub-Flavored Markdown with YAML frontmatter matching `templates/report.example.md` (do NOT hand-author raw HTML).
   - Use standard fenced blocks for rich visuals—no custom rendering modules needed:
     - ```` ```vega-lite ```` (or ```` ```chart ````) for any interactive chart/graph (line, bar, area, scatter, heatmap, sparkline).
     - ```` ```mermaid ```` for architecture, flow, sequence, ER, and state diagrams.
     - ```` ```<lang> title="path/to/file.py" start=10 highlight=12-15 ```` for Shiki syntax-highlighted code blocks (200+ languages).
     - ```` ```markets ```` (or `markets:` in frontmatter) for color-coded Market Movements tables.
     - `> [!NOTE]`, `> [!TIP]`, `> [!IMPORTANT]`, `> [!WARNING]`, `> [!CAUTION]` for styled callouts.
   - Never write HTML directly into `site/`; `site/` is compiled from `web/` via `npm --prefix web run build`.
6. **Validation**: After writing a report, always run `python3 scripts/build_site.py` to validate frontmatter, dates, URLs, and schema invariants. `scripts/serve.py` picks up new/updated reports from `data/reports/` immediately with zero rebuilds.
