---
name: daily-report
description: >-
  Generate today's daily briefing report from user-configured sources and
  agent-discovered resources, then validate it for the live web viewer.
  Use when asked to generate, run, or refresh the daily report.
---

# Daily Report Generation Procedure

Follow these steps in order to produce today's daily report.

## 1. Gather Snapshot & Prior Context

1. Run the source snapshotter:
   ```bash
   python3 scripts/fetch_sources.py
   ```
   This reads `config/sources.json`, resolves today's date (`today`) in `report.timezone`, concurrently fetches all enabled `stocks` (Yahoo with Stooq CSV fallback), `feeds`, `urls`, and `local_paths` (using `report.lookback_hours`), and includes `prior_report` plus `recent_covered_items` (last `dedup_days` daily reports) for deduplication.
2. Review `recent_covered_items` (and `prior_report.covered_items`) so you avoid repeating previously covered stories unless there is a meaningful update.
3. For configured `stocks`, use the returned prices and 1D/5D percentage moves to populate `markets` in frontmatter, and do quick targeted web searches for notable movers or broader market context (e.g., TSX drivers). If a quote fetch failed, check current price/change via web search or note the error in `notes`.
4. If any configured `urls` failed to fetch or need deeper context (e.g., JS-rendered pages), supplement them via web search.

## 2. Discover Additional Resources

If `agent_discovery.enabled` is `true`:
1. For each topic in `topics`, perform targeted web searches focusing on recent developments within `report.lookback_hours`.
2. Respect `agent_discovery.preferred_domains`, `excluded_domains`, and `max_discovered_items`.
3. Prioritize primary sources (official blogs, release notes, advisories, technical writeups) over low-signal summaries.

## 3. Write the Markdown Report

1. Follow `templates/report.example.md` using YAML frontmatter + GitHub-Flavored Markdown:
   - `date`: `"YYYY-MM-DD"` matching `today` from the snapshot (and filename prefix).
   - `kind`: `"daily"` for scheduled daily briefings (`data/reports/YYYY-MM-DD.md`), or `"one-off"` for ad-hoc deep dives (`data/reports/YYYY-MM-DD-<slug>.md`).
   - `tags`: optional list of short lowercase topic tags.
   - `title`: e.g. `"<report.title> — YYYY-MM-DD"`.
   - `generated_at`: human-readable local timestamp in `report.timezone`.
   - `market_status`: optional short market-session label when `markets` is present (e.g. `"Prior Close"`, `"Weekend · Prior Close"`).
   - `summary`: crisp 1-sentence highlight summary.
   - `executive_summary`: 3–5 high-signal bullet takeaways.
   - `markets`: optional list of tracked stock/index snapshots (`symbol`, `name`, `price`, `currency`, `change_pct`, `five_day_change_pct`, `note`, `url`).
   - `notes`: list of brief notes for any configured sources that failed to fetch (never fail silently).
2. In the Markdown body, group items under `## Topic Name` headings. For each item:
   - Include a clickable source link (`http(s)` URL or local path/repo name) and clearly label `[User Source]` or `[Agent Discovered]`.
   - Use standard fenced blocks whenever visuals add clarity:
     - ```` ```vega-lite ```` for interactive charts/graphs
     - ```` ```mermaid ```` for architecture/flow diagrams
     - ```` ```<lang> title="file.py" highlight=3-5 ```` for Shiki-highlighted code
     - `> [!NOTE]` / `> [!TIP]` / `> [!WARNING]` for callouts
3. Save scheduled daily briefings to `data/reports/YYYY-MM-DD.md`, and ad-hoc deep dives to `data/reports/YYYY-MM-DD-<slug>.md`.

## 4. Validate & Verify

1. Run:
   ```bash
   python3 scripts/build_site.py
   ```
   This validates every `.md` and `.json` report in `data/reports/` (frontmatter syntax, date/filename match, market values, URLs). The live web server (`scripts/serve.py`) picks up new reports automatically without rebuilding HTML.
2. Confirm `build_site.py` exits with code `0`.
3. Return a short terminal summary listing the report path, item counts (user-provided vs. agent-discovered), and any fetch errors.
