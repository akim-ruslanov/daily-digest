---
name: daily-report
description: >-
  Generate today's daily briefing HTML report from user-configured sources and
  agent-discovered resources, then rebuild the locally hosted site index. Use
  when asked to generate, run, or refresh the daily report.
---

# Daily Report Generation Procedure

Follow these steps in order to produce today's HTML report.

## 1. Read Configuration & Prior Context

1. Read `config/sources.json` to load report settings, `user_sources`, and `agent_discovery` preferences.
2. Check `site/reports/` for the most recent existing report (`YYYY-MM-DD.html`). If one exists, skim its headlines so you avoid duplicating already-covered items unless there is a new development.

## 2. Gather User-Provided Sources

1. Run the snapshot helper to fetch configured RSS/Atom feeds and inspect configured local paths/git repos:
   ```bash
   python3 scripts/fetch_sources.py
   ```
2. For any entries in `user_sources.urls`, inspect their latest content via web search or appropriate tools.

## 3. Discover Additional Resources

If `agent_discovery.enabled` is `true`:
1. For each topic in `user_sources.topics`, perform targeted web searches focusing on recent developments within `report.lookback_hours` (typically the last 24–36 hours).
2. Respect `agent_discovery.preferred_domains`, `excluded_domains`, and `max_discovered_items`.
3. Prioritize primary sources (official blogs, release notes, advisories, technical writeups) over low-signal summaries.

## 4. Write the HTML Report

1. Determine today's date in `report.timezone` (e.g., `YYYY-MM-DD`).
2. Follow the exact structure and CSS classes in `templates/report.html`:
   - Include `<meta name="report-date" content="YYYY-MM-DD">` and a crisp 1-sentence `<meta name="report-summary" content="...">`.
   - Open with an **Executive Summary** (3–5 high-signal bullet takeaways).
   - Group cards by topic section (`<section class="topic-section">`).
   - Label each card with either `badge-user` (`User Source`) or `badge-agent` (`Agent Discovered`).
   - Keep each summary concise (2–4 sentences explaining what happened and why it matters) with clickable source links and publication dates.
   - If a configured source failed to fetch, note it briefly in a "Source Status / Notes" section at the bottom rather than failing silently.
3. Save the file to `site/reports/YYYY-MM-DD.html`.

## 5. Rebuild Index & Verify

1. Run:
   ```bash
   python3 scripts/build_index.py
   ```
2. Confirm `site/reports/YYYY-MM-DD.html`, `site/index.html`, and `site/latest.html` exist and are non-empty.
3. Return a short terminal summary listing the report path, item counts (user-provided vs. agent-discovered), and any fetch errors.
