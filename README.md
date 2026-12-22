# Daily Report Agent (`agy`)

A local-first daily briefing and technical report system powered by Google Antigravity (`agy`). Reports are authored as **GitHub-Flavored Markdown with YAML frontmatter** (legacy `.json` reports remain fully supported) and rendered live by a pre-built **React + Vite SPA** with universal fenced-block renderers (**Shiki** for 200+ code languages, **Mermaid** for diagrams, **Vega-Lite** for interactive charts, plus color-coded Market Movements tables and GitHub-style callouts).

## Project Layout

```text
daily-report/
├── AGENTS.md                           # Project rules automatically loaded by agy
├── .agents/skills/daily-report/
│   └── SKILL.md                        # Step-by-step daily report generation workflow
├── config/sources.json                 # Customize topics, stocks, feeds, URLs, local paths
├── templates/
│   ├── report.example.md               # Primary Markdown + frontmatter report template
│   └── report.example.json             # Legacy structured JSON schema example
├── data/reports/                       # Generated YYYY-MM-DD.md / YYYY-MM-DD-slug.md (gitignored)
├── web/                                # React + TypeScript + Vite SPA (Shiki, Mermaid, Vega-Lite)
├── site/                               # Compiled SPA output served by scripts/serve.py (gitignored)
├── scripts/
│   ├── common.py                       # Shared config loader, timezone/date, atomic IO helpers
│   ├── reports_store.py                # Unified .md + legacy .json parser, validator, & mtime cache
│   ├── fetch_sources.py                # Stage 1: Concurrent stdlib stocks (Yahoo+Stooq), RSS/Atom, URL & local snapshotter
│   ├── llm_backends.py                 # Swappable synthesis backends (agy_cli, gemini_api, openai_compat)
│   ├── generate_brief.py               # Stage 2: Snapshot JSON -> Markdown briefing generator (agent-agnostic)
│   ├── build_site.py                   # Stage 3: Strict CLI validator (directory or staged --file)
│   ├── serve.py                        # Stage 4: Stdlib SPA + live /api/reports & /health HTTP server (port 8790)
│   └── run_report.sh                   # Thin pipeline glue: flock -> fetch -> generate -> validate -> atomic publish
├── Dockerfile                          # Multi-stage Node builder -> minimal Python 3.13 runtime
├── docker-compose.yml                  # Local Docker Compose setup (port 8790, ./data:/data:ro)
├── .github/workflows/deploy.yml        # CI tests + Docker smoke test + Coolify deploy
├── SELF_HOSTING.md                     # Coolify + Tailscale + host agy timer setup guide
├── tests/                              # Stdlib unittest suite
└── deploy/                             # systemd user services/timer, cron, and sidecar examples
```

## Supported Markdown Visuals (Zero Custom Modules Needed)

Drop any `.md` file with YAML frontmatter into `data/reports/` and `scripts/serve.py` serves it immediately:

- **Interactive Charts (`` ```vega-lite `` or `` ```chart ``)**: Any Vega-Lite JSON spec (bar, line, area, scatter, heatmap, sparkline, layered) with responsive dark/light theming and tooltips.
- **Diagrams (`` ```mermaid ``)**: Flowcharts, sequence, state, ER, Gantt, and timelines with strict security mode and source toggle.
- **Syntax-Highlighted Code (`` ```<lang> title="file.py" start=10 highlight=12-15 ``)**: Powered by **Shiki** (200+ languages), line numbers, highlighted ranges, and one-click copy.
- **Market Movements (`markets:` in frontmatter or `` ```markets `` JSON block)**: Color-coded 1D / 5D delta pills.
- **Callouts**: GitHub-style `> [!NOTE]`, `> [!TIP]`, `> [!IMPORTANT]`, `> [!WARNING]`, `> [!CAUTION]`.

## Quick Start

### 1. Build the Web Viewer (Once)
```bash
npm --prefix web install
npm --prefix web run build
```

### 2. Configure Sources
Edit `config/sources.json` to set `report`, `user_sources` (`topics`, `stocks`, `feeds`, `urls`, `local_paths`), and `agent_discovery`.

### 3. Generate & Validate Reports
Generate interactively inside `agy` (`Generate today's daily report`) or via the decoupled 3-stage pipeline:
```bash
# Default (local agy CLI)
./scripts/run_report.sh

# Or swap to a direct API key backend (no agy required)
DAILY_REPORT_BACKEND=gemini_api GEMINI_API_KEY=... ./scripts/run_report.sh
DAILY_REPORT_BACKEND=openai_compat OPENAI_API_KEY=... ./scripts/run_report.sh
```
Each stage can also run independently on plain files:
```bash
python3 scripts/fetch_sources.py --out data/snapshots/2026-12-21.json
python3 scripts/generate_brief.py --snapshot data/snapshots/2026-12-21.json --out data/reports/.2026-12-21.md.tmp --backend agy_cli
python3 scripts/build_site.py --file data/reports/.2026-12-21.md.tmp --expected-date 2026-12-21
```

### 4. Host Locally (or Deploy via Coolify)
```bash
python3 scripts/serve.py --host 127.0.0.1 --port 8790
```
Or with Docker Compose (multi-stage build compiles `web/` automatically):
```bash
docker compose up --build -d
```
Then open `http://127.0.0.1:8790/`. Any new `.md` or `.json` file added to `data/reports/` appears immediately without restarting or rebuilding.

### 5. Run Tests
```bash
python3 -m unittest discover -s tests -v
```
