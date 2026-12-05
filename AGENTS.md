# Daily Report Project Rules

This repository generates daily HTML briefing reports using `agy` and hosts them locally from `site/`.

## Core Conventions

1. **Sources**: Combine user-provided sources from `config/sources.json` (`feeds`, `urls`, `local_paths`, `topics`) with self-discovered recent primary sources matching `topics` and `agent_discovery` rules.
2. **Attribution & Labeling**:
   - Every item MUST link to its source URL (or clearly name the local path/repo).
   - Tag user-provided items with `<span class="badge badge-user">User Source</span>` and self-discovered items with `<span class="badge badge-agent">Agent Discovered</span>`.
3. **Deduplication**: Always inspect the most recent prior report in `site/reports/` (if any) before writing today's report. Do not repeat previously covered stories unless there is a meaningful update.
4. **Output Format**:
   - Write each daily report to `site/reports/YYYY-MM-DD.html` using `templates/report.html` as the structural template and linking `../assets/style.css`.
   - Always set `<meta name="report-date" content="YYYY-MM-DD">` and `<meta name="report-summary" content="...">`.
   - Escape HTML entities properly and avoid raw unescaped external snippets.
5. **Index Rebuild**: After writing a report, always run `python3 scripts/build_index.py` so `site/index.html` and `site/latest.html` stay up to date.
