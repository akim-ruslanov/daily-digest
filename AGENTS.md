# Daily Report Project Rules

This repository generates daily HTML briefing reports using `agy` and hosts them locally from `site/`.

## Core Conventions

1. **Two Report Categories**:
   - **Daily Reports (`"kind": "daily"`)**: Scheduled daily briefings saved to `data/reports/YYYY-MM-DD.json`.
   - **One-Off Reports (`"kind": "one-off"`)**: Ad-hoc code walkthroughs, architecture reviews, and deep dives saved to `data/reports/YYYY-MM-DD-<slug>.json` (lowercase kebab-case slug, optional `"tags"`, `"bullets"`, and IDE `"code_blocks"`). Never save one-off reports to bare `YYYY-MM-DD.json` so scheduled daily runs never overwrite them.
2. **Sources**: For daily reports, combine user-provided sources from `config/sources.json` (`stocks`, `feeds`, `urls`, `local_paths`, `topics`) with self-discovered recent primary sources matching `topics` and `agent_discovery` rules.
3. **Attribution & Labeling**:
   - Every item MUST include its `http(s)` `url` (or omit `url` and clearly name the local path/repo in `source_name`).
   - Set `"source_type": "user"` for user-provided sources and `"source_type": "agent"` for self-discovered items.
4. **Deduplication**: For daily reports, check `prior_report` in the `fetch_sources.py` snapshot (loaded from the most recent `"daily"` report, ignoring one-offs) before writing today's report. Do not repeat previously covered stories unless there is a meaningful update.
5. **Structured Output Contract**:
   - Write each report as structured JSON to `data/reports/` matching `templates/report.example.json` (plain text fields — do NOT hand-author HTML).
   - Never write HTML directly into `site/`; all HTML files under `site/` are deterministically generated.
6. **Site Build**: After writing a report JSON, always run `python3 scripts/build_site.py` so `site/reports/<stem>.html`, `site/index.html`, `site/daily.html`, `site/one-offs.html`, and `site/latest.html` are validated and rebuilt atomically.
