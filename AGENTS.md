# Daily Report Project Rules

This repository generates daily HTML briefing reports using `agy` and hosts them locally from `site/`.

## Core Conventions

1. **Sources**: Combine user-provided sources from `config/sources.json` (`stocks`, `feeds`, `urls`, `local_paths`, `topics`) with self-discovered recent primary sources matching `topics` and `agent_discovery` rules.
2. **Attribution & Labeling**:
   - Every item MUST include its `http(s)` `url` (or omit `url` and clearly name the local path/repo in `source_name`).
   - Set `"source_type": "user"` for user-provided sources and `"source_type": "agent"` for self-discovered items.
3. **Deduplication**: Check `prior_report` in the `fetch_sources.py` snapshot (loaded from the most recent `data/reports/YYYY-MM-DD.json`) before writing today's report. Do not repeat previously covered stories unless there is a meaningful update.
4. **Structured Output Contract**:
   - Write each daily report as structured JSON to `data/reports/YYYY-MM-DD.json` matching `templates/report.example.json` (plain text fields — do NOT hand-author HTML).
   - Never write HTML directly into `site/`; all HTML files under `site/` are deterministically generated.
5. **Site Build**: After writing `data/reports/YYYY-MM-DD.json`, always run `python3 scripts/build_site.py` so `site/reports/YYYY-MM-DD.html`, `site/index.html`, and `site/latest.html` are validated and rebuilt atomically.
