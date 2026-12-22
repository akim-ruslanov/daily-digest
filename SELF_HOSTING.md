# Self-Hosting & CI/CD Guide (Debian + Coolify + Tailscale)

This project uses the same homelab deployment pattern as `easy-drop-in` and [`akim-ruslanov/deploy_workflows`](https://github.com/akim-ruslanov/deploy_workflows):

- **Web Server (Coolify Docker container, port `8790`)** — deployed automatically on every push to `main` via GitHub Actions + Tailscale + Coolify.
- **Agent (`agy`, host `systemd --user` timer)** — runs natively on the Debian server using your authenticated `agy` CLI (or a direct API backend via `DAILY_REPORT_BACKEND`), auto-pulls `main` before each run (`DAILY_REPORT_AUTO_PULL=1`), and writes `data/reports/YYYY-MM-DD.md`.
- **Shared read-only bind mount (`/data:ro`)** — the Coolify container mounts `/home/mika/code/daily-report/data` read-only at `/data`, runs `scripts/serve.py`, and serves live Markdown reports via mtime-cached `/api/reports` with zero rebuilds.

```text
GitHub push to main
   │
   ▼
GitHub Actions (.github/workflows/deploy.yml)
   ├── 1. CI: unittest + bash -n + docker build + /health smoke test
   └── 2. Reusable workflow (akim-ruslanov/deploy_workflows)
          └── Tailscale (tag:ci) ──▶ Coolify Deploy API
                                        │
                                        ▼
                       Coolify container (port 8790)
                       ├── serves /app/site + GET /health + /api/reports
                       ├── live mtime cache reads /data/reports/*.md
                       └── read-only bind mount:
                           /home/mika/code/daily-report/data -> /data:ro
                                        ▲
                                        │ writes YYYY-MM-DD.md
                       Host systemd timer (07:30 daily)
                       └── scripts/run_report.sh (fetch -> generate -> validate -> mv)
```

---

## One-Time Setup

### 1. Push this repo to GitHub
```bash
cd /home/mika/code/daily-report
git rm --cached site/index.html 2>/dev/null || true
git add -A
git commit -m "Add Coolify CI/CD, Docker web server, and market movements"
gh repo create akim-ruslanov/daily-report --private --source=. --remote=origin --push
```

### 2. Create the Coolify Resource
1. In Coolify (`http://<server-tailscale-ip>:8000`), open your project → **+ Add Resource** → select `akim-ruslanov/daily-report` (`main` branch).
2. **Build Pack:** `Dockerfile` (location `/Dockerfile`).
3. **Configuration → General:**
   - **Ports Exposes:** `8790`
   - **Ports Mappings:** `8790:8790` *(keeps `8787` free for `easy-drop-in`)*
4. **Configuration → Healthcheck:**
   - Enabled on path `/health`, port `8790` (also built into `Dockerfile`).
5. **Configuration → Persistent Storage → + Add → Bind Mount:**
   - **Source Path (Host):** `/home/mika/code/daily-report/data`
   - **Destination Path (Container):** `/data`
   - *(Read-only is sufficient; the container renders HTML into its own `/app/site`.)*
6. **Configuration → Advanced:**
   - Uncheck **Auto Deploy** (so GitHub Actions runs tests and Docker smoke tests first, then triggers Coolify).
7. Click **Deploy** once and copy the resource's **Application UUID**.

### 3. Bootstrap GitHub Actions Secrets (One Command)
Using your existing `/home/mika/code/deploy_workflows` bootstrapper:
```bash
cd /home/mika/code/deploy_workflows
./scripts/bootstrap-repo-secrets.sh akim-ruslanov/daily-report <COOLIFY_APP_UUID>
```
This configures `COOLIFY_API_TOKEN`, `COOLIFY_BASE_URL`, `TS_OAUTH_CLIENT_ID`, `TS_OAUTH_SECRET`, and the `COOLIFY_APP_UUID` repository variable automatically.

### 4. Enable the Daily `agy` Agent Timer on the Debian Host
```bash
mkdir -p ~/.config/systemd/user
cp /home/mika/code/daily-report/deploy/daily-report.service \
   /home/mika/code/daily-report/deploy/daily-report.timer \
   ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now daily-report.timer
systemctl --user list-timers
```
*(Ensure linger is enabled once: `sudo loginctl enable-linger "$USER"`.)*

### 5. Access from Your Mac / Tailnet
- **Via Tailscale Serve (private HTTPS on another port or path):**
  ```bash
  sudo tailscale serve --bg --https=8790 http://127.0.0.1:8790
  ```
  Then open `https://<debian-hostname>.<tailnet>.ts.net:8790/`.
- **Or direct Tailscale IP:** `http://<server-tailscale-ip>:8790/`
- **Or via Rex port forward:** `http://localhost:8790/`

---

## Verification Checklist
- [ ] `curl http://127.0.0.1:8790/health` returns `{"ok": true, "reports": ...}`
- [ ] Pushing to `main` runs `.github/workflows/deploy.yml` and triggers Coolify
- [ ] Running `./scripts/run_report.sh` on the host updates `data/reports/YYYY-MM-DD.md` and appears live in the Coolify container immediately
