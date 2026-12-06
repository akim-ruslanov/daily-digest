# Daily Report Agent (`agy`)

A local-first daily briefing generator powered by Google Antigravity (`agy`). It combines **user-provided sources** (feeds, URLs, local repos/notes, topics) with **agent-discovered resources**, writes validated JSON reports, renders a clean static HTML site, and serves it locally.

## Project Layout

```text
daily-report/
├── AGENTS.md                           # Project rules automatically loaded by agy
├── .agents/skills/daily-report/
│   └── SKILL.md                        # Step-by-step daily report generation workflow
├── config/sources.json                 # Edit this to customize topics, feeds, URLs, local paths
├── templates/report.example.json       # Structured JSON report schema example
├── data/reports/                       # Generated YYYY-MM-DD.json reports (gitignored)
├── scripts/
│   ├── common.py                       # Shared config loader, timezone/date, HTML & atomic IO helpers
│   ├── fetch_sources.py                # Concurrent stdlib stocks, RSS/RDF/Atom, URL & local path snapshotter
│   ├── build_site.py                   # Validates JSON reports and renders site HTML atomically
│   ├── serve.py                        # Hardened local HTTP server (default port 8790, /health, --watch)
│   └── run_report.sh                   # Single canonical headless agy runner (TZ-aware, flock, auto-pull, logging)
├── Dockerfile                          # Minimal Python 3.13 container for Coolify / Docker self-hosting
├── docker-compose.yml                  # Local Docker Compose setup (port 8790, ./data:/data:ro)
├── .github/workflows/deploy.yml        # CI tests + Docker smoke test + Coolify deploy via deploy_workflows
├── SELF_HOSTING.md                     # Coolify + Tailscale + host agy timer setup guide
├── site/                               # Hosted static site root
│   ├── assets/style.css
│   ├── reports/                        # Rendered YYYY-MM-DD.html reports (gitignored)
│   ├── index.html                      # Rendered archive + latest report landing page (gitignored)
│   └── latest.html                     # Redirects to newest report or index.html (gitignored)
├── tests/                              # Stdlib unittest suite
└── deploy/                             # systemd user services/timer, cron, and sidecar examples
```

## Quick Start

### 1. Switch into the project in `agy`
```bash
cd /home/mika/code/daily-report
agy --project daily-report --new-project
```

### 2. Configure your sources
Edit `config/sources.json` to set your:
- `report` — title, IANA timezone (`report.timezone`), `max_items_per_section`, `lookback_hours`
- `user_sources.topics` — subjects you care about (also drives agent self-discovery)
- `user_sources.stocks` — ticker watchlist (e.g., `GOOGL`, `SPY`, `XEQT.TO`, `^GSPTSE`) for the Market Movements table
- `user_sources.feeds` — RSS/RDF/Atom feeds
- `user_sources.urls` — specific web pages or changelogs
- `user_sources.local_paths` — local directories, markdown notes, or git repos
- `agent_discovery` — guidance, domain preferences, and max discovered items

### 3. Generate a report (or build initial empty site)
Initialize the static site before the first report:
```bash
python3 scripts/build_site.py
```
Generate interactively inside `agy`:
```text
Generate today's daily report
```
Or run headless from the shell:
```bash
./scripts/run_report.sh
```

### 4. Host reports locally (or deploy via Coolify)
See [SELF_HOSTING.md](SELF_HOSTING.md) for the full **Coolify + Tailscale + GitHub Actions deploy-on-push** setup (matching `easy-drop-in`).

Run manually (defaults to loopback `127.0.0.1:8790`; pass `--host 0.0.0.0` only if you want LAN access):
```bash
python3 scripts/serve.py --host 127.0.0.1 --port 8790 --watch
```
Or with Docker Compose:
```bash
docker compose up --build -d
```
Or install as a persistent user `systemd` service:
```bash
mkdir -p ~/.config/systemd/user
cp deploy/daily-report-web.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now daily-report-web.service
```
Then open `http://127.0.0.1:8790/`.

### 5. Schedule daily runs
**Option A — `systemd` user timer (recommended on Debian):**
```bash
mkdir -p ~/.config/systemd/user
cp deploy/daily-report.service deploy/daily-report.timer ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now daily-report.timer
systemctl --user list-timers
```
*(Run `sudo loginctl enable-linger "$USER"` so user timers & web server keep running when logged out.)*

**Option B — `cron`:** See `deploy/cron.example`.

**Option C — Antigravity Sidecar:** Copy `deploy/sidecar.json.example` to `~/.gemini/config/sidecars/daily-report/sidecar.json`.

### 6. Run tests
```bash
python3 -m unittest discover -s tests -v
```
