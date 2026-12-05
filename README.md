# Daily Report Agent (`agy`)

A local-first daily briefing generator powered by Google Antigravity (`agy`). It combines **user-provided sources** (feeds, URLs, local repos/notes, topics) with **agent-discovered resources**, publishes clean HTML reports, and serves them locally from your Debian server.

## Project Layout

```text
daily-report/
├── AGENTS.md                           # Project rules automatically loaded by agy
├── .agents/skills/daily-report/
│   └── SKILL.md                        # Step-by-step daily report generation workflow
├── config/sources.json                 # Edit this to customize topics, feeds, URLs, local paths
├── scripts/
│   ├── fetch_sources.py                # Stdlib RSS/Atom + local path/git snapshotter
│   ├── build_index.py                  # Rebuilds site/index.html and site/latest.html
│   ├── serve.py                        # Lightweight local HTTP server (default port 8787)
│   └── run_report.sh                   # Headless agy runner with logging
├── templates/report.html               # HTML report structure & metadata contract
├── site/                               # Hosted static site root
│   ├── assets/style.css
│   ├── reports/                        # Generated YYYY-MM-DD.html reports
│   ├── index.html                      # Archive + latest report landing page
│   └── latest.html                     # Redirects straight to the newest report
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
- `user_sources.topics` — subjects you care about (also drives agent self-discovery)
- `user_sources.feeds` — RSS/Atom feeds
- `user_sources.urls` — specific web pages or changelogs
- `user_sources.local_paths` — local directories, markdown notes, or git repos
- `agent_discovery` — guidance, domain preferences, and max discovered items

### 3. Generate a report
Interactive (inside `agy` in this directory):
```text
Generate today's daily report
```
Or headless from the shell:
```bash
./scripts/run_report.sh
```

### 4. Host reports locally
Run manually:
```bash
python3 scripts/serve.py --host 0.0.0.0 --port 8787
```
Or install as a persistent user `systemd` service:
```bash
mkdir -p ~/.config/systemd/user
cp deploy/daily-report-web.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now daily-report-web.service
```
Then open `http://<server-ip>:8787/` (or `http://127.0.0.1:8787/`).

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
