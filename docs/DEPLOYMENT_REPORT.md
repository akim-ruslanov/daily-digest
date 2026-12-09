# How Git-to-Coolify Deployment Works (and What Every Secret Does)

This report explains the exact end-to-end flow that runs when you `git push origin main` in this repo, what each GitHub secret/variable accomplishes, and why the design keeps your Debian homelab private.

---

## End-to-End Architecture

```mermaid
sequenceDiagram
    actor You
    participant GH as GitHub Actions (ubuntu-24.04)
    participant TS as Tailscale Control Plane
    participant Coolify as Coolify on Debian (:8000 via Tailnet)
    participant App as daily-report Container (:8790)

    You->>GH: git push origin main
    rect rgb(239, 246, 255)
        Note over GH: Job 1: ci (NO homelab secrets used)
        GH->>GH: Run unittest + bash -n
        GH->>GH: docker build + /health smoke test
    end

    rect rgb(245, 243, 255)
        Note over GH,TS: Job 2: deploy — Join private Tailnet
        GH->>TS: OAuth login (TS_OAUTH_CLIENT_ID + TS_OAUTH_SECRET)
        TS-->>GH: Mint ephemeral auth key (tag:ci)
        GH->>TS: tailscale up (WireGuard tunnel established)
    end

    rect rgb(236, 253, 245)
        Note over GH,App: Trigger Coolify over encrypted Tailnet
        GH->>Coolify: POST {COOLIFY_BASE_URL}/api/v1/deploy?uuid={COOLIFY_APP_UUID}<br/>Authorization: Bearer {COOLIFY_API_TOKEN}
        Coolify-->>GH: HTTP 200 (deployment queued)
        GH->>TS: Job ends -> ephemeral tag:ci node auto-deleted
        Coolify->>Coolify: Pull latest main (via GitHub App) & docker build
        Coolify->>App: Start container (:8790) + mount /data -> /home/mika/code/daily-report/data
        App->>App: serve.py --watch renders /data/reports/*.json -> /app/site
        Coolify->>App: GET /health -> {"ok": true, "reports": N}
    end
```

---

## Why There Are Two Separate Jobs (`ci` vs. `deploy`)

In [`.github/workflows/deploy.yml`](../.github/workflows/deploy.yml):

1. **`ci` (Build & Test)** runs on both Pull Requests and pushes to `main`.
   - Uses **zero** homelab secrets.
   - Runs your 19 Python unit tests (`unittest`), validates `scripts/run_report.sh` (`bash -n`), builds the `Dockerfile`, starts a temporary container on port `18790`, and verifies `GET /health` returns `"ok": true` and `GET /` renders `Daily Briefing`.
   - If anything fails, the workflow stops immediately—your live Coolify container is untouched.
2. **`deploy` (Trigger Coolify Deploy)** only runs when `needs: ci` succeeds **and** the event is `push` to `main` or manual `workflow_dispatch` (never on PRs).

---

## Every Secret & Variable Explained

| Name | Kind | Where It's Used | What It Accomplishes | Blast Radius If Leaked |
|---|---|---|---|---|
| `TS_OAUTH_CLIENT_ID` | Secret | `tailscale/github-action@v4` | Public identifier for your Tailscale OAuth client (`k...CNTRL`). Tells Tailscale *which* OAuth client is asking for a temporary key. | Useless alone without `TS_OAUTH_SECRET`. |
| `TS_OAUTH_SECRET` | Secret | `tailscale/github-action@v4` | Authenticates that OAuth client (`tskey-client-...`) so the GitHub runner can mint a **single-use, ephemeral Tailscale auth key** tagged `tag:ci`. | Limited to joining your Tailnet *only* as `tag:ci` (cannot modify Tailnet settings or assume your personal identity; can be locked in ACLs to `<debian-ip>:8000` only). |
| `COOLIFY_BASE_URL` | Secret | `curl` deploy step | Private Tailnet address of your Coolify server (`http://100.x.y.z:8000`). Kept as a secret so your Tailscale IP isn't hardcoded in git history. | Not reachable from the public internet without being inside your Tailnet. |
| `COOLIFY_API_TOKEN` | Secret | `Authorization: Bearer ...` header | Proves to Coolify's HTTP API that the caller is authorized to trigger deployments (`deploy` permission only). | Cannot be used unless caller is also on your Tailnet; scoped to `deploy` so it cannot read app secrets or administer Coolify. |
| `COOLIFY_APP_UUID` | Variable | `?uuid=...` query param | Tells Coolify *which* application to redeploy (e.g. `daily-digest` vs. `easy-drop-in`). Plain variable because an app ID isn't sensitive on its own. | None without Tailnet access + `COOLIFY_API_TOKEN`. |
| `GITHUB_TOKEN` *(automatic)* | Built-in | `actions/checkout@v4` | Auto-injected by GitHub per run and restricted by `permissions: contents: read` so CI can only clone the repo. | Expires immediately when the job ends. |
| Coolify GitHub App *(in Coolify)* | Coolify-side | Coolify build step | Used by Coolify *on your Debian server* to `git clone` your private repo after the webhook fires. GitHub Actions never handles this credential. | Stays strictly inside your local Coolify server. |

---

## Step-by-Step: What Happens Under the Hood on `git push`

### 1. Why Tailscale OAuth Is Used Instead of Opening Port 8000
Coolify listens on port `8000` on your Debian server. Exposing port `8000` on your home router to the public internet would expose your deployment control plane to the whole world.

Instead, the `deploy` job installs Tailscale inside the temporary GitHub Actions VM (`ubuntu-24.04`) and uses `TS_OAUTH_CLIENT_ID` + `TS_OAUTH_SECRET` to:
1. Ask Tailscale's API to mint a short-lived **ephemeral auth key** with `tags: ["tag:ci"]` (which is why the OAuth client needed **`Keys → Auth Keys: Write`** and **`tag:ci`**).
2. Run `tailscale up` on the GitHub VM, creating a peer-to-peer encrypted WireGuard tunnel directly to your Debian server.
3. Because the key is **ephemeral**, the moment the GitHub Actions job finishes and the VM shuts down, Tailscale automatically removes the temporary runner node from your Tailnet.

*(Why `ubuntu-24.04`? Newer `ubuntu-latest` images ship `sudo-rs`, which ignores `sudo -E` and drops environment variables expected by `tailscale/github-action@v4`. Pinning `ubuntu-24.04` uses classic GNU `sudo`.)*

### 2. Why Coolify Needs `COOLIFY_API_TOKEN` + `COOLIFY_APP_UUID`
Once the runner is on your Tailnet, it sends one authenticated HTTP POST:
```http
POST http://<tailscale-ip>:8000/api/v1/deploy?uuid=<COOLIFY_APP_UUID>&force=false
Authorization: Bearer <COOLIFY_API_TOKEN>
Accept: application/json
```
- **Tailscale** enforces *network-level* trust ("is this caller on my private mesh?").
- **`COOLIFY_API_TOKEN`** enforces *application-level* trust ("is this caller allowed to trigger deploys?").
- **`COOLIFY_APP_UUID`** selects the exact Coolify resource to rebuild.
- **`force=false`** reuses Docker build cache for fast deploys (you can flip it to `true` via GitHub's **Run workflow** button if you ever want a clean no-cache rebuild).

### 3. What Coolify Does After Returning `200 OK`
Coolify's webhook returns `200 OK` immediately (meaning "deployment queued"), then on your Debian server Coolify:
1. Clones the latest `main` commit from GitHub using your Coolify GitHub App.
2. Builds [`Dockerfile`](../Dockerfile) (`python:3.13-slim`, non-root user `app`, copying `config/`, `scripts/`, `site/assets/`).
3. Starts the new container on `8790:8790` with the host bind mount `/home/mika/code/daily-report/data` → `/data`.
4. `scripts/serve.py --watch` immediately runs `build_site.py` to render all `/data/reports/*.json` into `/app/site` using the newly deployed code/CSS, then starts serving on `:8790`.
5. Coolify polls `GET /health` until it sees `200 OK` (`{"ok": true, "reports": N}`), then swaps traffic over cleanly.

### 4. Separation of Code Deploys vs. Daily Content Updates
- **Code / CSS / template changes** flow through **GitHub → CI → Tailscale → Coolify** (container rebuild).
- **Daily report JSONs** are written locally by your host `agy` agent (`scripts/run_report.sh`) into `/home/mika/code/daily-report/data/reports/YYYY-MM-DD.json`. Because that folder is bind-mounted into the Coolify container at `/data`, `serve.py --watch` detects the new JSON within ~10 seconds and atomically rebuilds HTML—**no git push, no secrets, and no container restart needed**.
