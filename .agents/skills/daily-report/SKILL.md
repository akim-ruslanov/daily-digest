---
name: daily-report
description: >-
  Generate today's daily briefing report from user-configured sources and
  agent-discovered resources, then rebuild the locally hosted static HTML site.
  Use when asked to generate, run, or refresh the daily report.
---

# Daily Report Generation Procedure

Follow these steps in order to produce today's daily report.

## 1. Gather Snapshot & Prior Context

1. Run the source snapshotter:
   ```bash
   python3 scripts/fetch_sources.py
   ```
   This reads `config/sources.json`, resolves today's date (`today`) in `report.timezone`, concurrently fetches all configured `stocks`, `feeds`, `urls`, and `local_paths` (using `report.lookback_hours`), and includes `prior_report` (the latest report's covered titles and URLs) for deduplication.
2. Review `prior_report.covered_items` so you avoid repeating previously covered stories unless there is a meaningful update.
3. For configured `stocks`, use the returned prices and 1D/5D percentage moves to populate `markets`, and do quick targeted web searches for notable movers or broader market context (e.g., TSX drivers). If a quote fetch failed, check current price/change via web search or note the error in `notes`.
4. If any configured `urls` failed to fetch or need deeper context (e.g., JS-rendered pages), supplement them via web search.

## 2. Discover Additional Resources

If `agent_discovery.enabled` is `true`:
1. For each topic in `topics`, perform targeted web searches focusing on recent developments within `report.lookback_hours`.
2. Respect `agent_discovery.preferred_domains`, `excluded_domains`, and `max_discovered_items`.
3. Prioritize primary sources (official blogs, release notes, advisories, technical writeups) over low-signal summaries.

## 3. Write the Structured JSON Report

1. Follow the exact schema in `templates/report.example.json`:
   - `date`: `"YYYY-MM-DD"` matching `today` from the snapshot (and the filename prefix).
   - `kind`: `"daily"` for scheduled daily briefings (`data/reports/YYYY-MM-DD.json`), or `"one-off"` for ad-hoc code walkthroughs / deep dives (`data/reports/YYYY-MM-DD-<slug>.json`).
   - `tags`: optional list of short lowercase topic tags (especially useful on `"one-off"` reports, e.g. `["python", "walkthrough"]`).
   - `title`: e.g. `"<report.title> — YYYY-MM-DD"`.
   - `generated_at`: human-readable local timestamp in `report.timezone`.
   - `summary`: crisp 1-sentence highlight summary.
   - `executive_summary`: 3–5 high-signal bullet takeaways (plain text).
   - `markets`: optional array of tracked stock/index snapshots (`symbol`, `name`, `price`, `currency`, `change_pct`, `five_day_change_pct`, short `note`, `url`) rendered as a compact Market Movements table.
   - `sections`: array of `{ "name": "...", "items": [...] }` grouped by topic (respect `report.max_items_per_section`), where each item has:
     - `title`: concise item headline
     - `url`: `http://` or `https://` source URL (omit or `null` only for local files/repos)
     - `source_type`: `"user"` or `"agent"`
     - `source_name`: feed, publication, or local path/repo name
     - `published`: publication date (`YYYY-MM-DD` when known)
     - `summary`: 2–4 plain-text sentences explaining what happened and why it matters
   - `notes`: list of brief notes for any configured sources that failed to fetch (never fail silently).
2. Save scheduled daily briefings to `data/reports/YYYY-MM-DD.json` (`"kind": "daily"`), and ad-hoc deep dives / code walkthroughs to `data/reports/YYYY-MM-DD-<slug>.json` (`"kind": "one-off"`).

## 4. Build Site & Verify

1. Run:
   ```bash
   python3 scripts/build_site.py
   ```
   This validates every JSON report, renders `site/reports/<stem>.html` with safe HTML escaping, and atomically updates `site/index.html`, `site/daily.html`, `site/one-offs.html`, and `site/latest.html` (which points to the newest daily report).
2. Confirm `build_site.py` exits with code `0` and that the rendered report HTML plus `site/index.html`, `site/daily.html`, `site/one-offs.html`, and `site/latest.html` exist.
3. Return a short terminal summary listing the report path, item counts (user-provided vs. agent-discovered), and any fetch errors.
