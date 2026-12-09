# Personal Agent — Code Walkthrough & Owner's Manual

A practical walkthrough of `~/code/personal-agent` as updated on **2026-12-08** (after the `controller.py` refactor, hardened backoff scheduler, Docker/Coolify + `systemd` setup, and switch to headless `agy` CLI). Designed so you can understand every moving part and manage, debug, and extend the bot yourself.

---

## 1. Big-Picture Architecture

`personal-agent` is a **single-process Python 3.12 (`asyncio`) app** with zero external services (no Redis, no HTTP server, no separate worker queue).

```mermaid
flowchart LR
    User["You (Discord Channel / Thread)"] <--> Bot["PersonalAgentBot\n(bot.py)"]
    Bot <--> Ctrl["WorkflowController\n(controller.py)"]
    Bot -->|"Plain English\n(per-channel lock)"| LLM["LLMRouter\n(llm.py -> agy -p --output-format json)"]
    Ctrl <--> DB[("SQLite WAL\n(db.py -> data/agent.db)\njobs • seen_items • chat_messages")]
    Bot <--> DB
    Sched["JobScheduler\n(scheduler.py — 15s poll)"] <--> DB
    Sched -->|"Due / triggered jobs"| Reg["SkillRegistry\n(skills/__init__.py)"]
    Reg --> CL["CraigslistSkill\n(skills/craigslist.py)"]
    CL <-->|"httpx + BS4"| Web["Craigslist Search"]
    Sched -->|"Embeds / State-change errors / Recovery"| Bot
```

### Message Lifecycle (How a Discord Message Flows Through the Code)

```mermaid
sequenceDiagram
    actor You
    participant Bot as bot.py (PersonalAgentBot)
    participant Ctrl as controller.py (WorkflowController)
    participant LLM as llm.py (LLMRouter -> agy CLI)
    participant DB as db.py (SQLite WAL)
    participant Sched as scheduler.py (JobScheduler)

    You->>Bot: Send message in channel or workflow thread
    Bot->>Bot: Check ALLOWED_USER_IDS, strip @mention, resolve thread_job, check ALLOWED_CHANNEL_IDS

    alt Starts with "!" (Fast Path — No LLM)
        Bot->>Ctrl: parse_bang_command(content, thread_job_id)
        alt Local command (!help / !status / !reset)
            Bot->>You: Reply immediately
        else Workflow command (!jobs / !check / !pause / !resume / !delete)
            Ctrl-->>Bot: Canonical AgentDecision
            Bot->>Ctrl: handle_decision(decision, thread_job)
        end
    else Natural Language (LLM Path)
        Bot->>Bot: Acquire _channel_locks[channel_id] + typing()
        Bot->>DB: Load recent chat_messages + jobs + thread seen_items
        Bot->>LLM: decide(...) -> subprocess `agy -p ... --mode plan --output-format json`
        LLM-->>Bot: Validated AgentDecision
        Bot->>DB: append_chat_turn(user, reply) & trim rolling window
        Bot->>Ctrl: handle_decision(decision, thread_job)
    end

    Ctrl-->>Bot: ActionOutcome(reply, run_job_id?, create_spec?)
    alt create_spec present
        Bot->>Bot: Create public thread "Watch: <name>"
        Bot->>DB: create_job(...)
        Bot->>Sched: trigger_job(job.id) (non-blocking baseline scan)
        Bot->>You: Post workflow details in new thread
    else run_job_id present
        Bot->>Sched: await run_job(job_id)
        Bot->>You: Post embeds or "No new alerts."
    else Normal reply
        Bot->>You: _reply_chunked(reply) (1950-char chunks)
    end
```

---

## 2. File-by-File Code Walkthrough

### `src/personal_agent/__main__.py` — Entrypoint
The whole process starts in `main()`:
1. Loads `Settings.from_env()` and sets up standard logging.
2. Runs `settings.validate_for_bot()` (fails fast if `DISCORD_BOT_TOKEN` or `ALLOWED_USER_IDS` are missing).
3. Instantiates `Database`, `LLMRouter`, `create_default_registry()`, and `PersonalAgentBot`.
4. Calls `bot.run(settings.discord_bot_token, log_handler=None)`.

### `src/personal_agent/config.py` — Configuration
Frozen `Settings` dataclass populated from environment variables (`.env` locally, or Coolify runtime env vars in Docker):

| Variable | Default | Purpose |
|---|---|---|
| `DISCORD_BOT_TOKEN` | *(required)* | Discord bot login token |
| `ALLOWED_USER_IDS` | *(required)* | Comma-separated Discord user IDs permitted to talk to the bot |
| `ALLOWED_CHANNEL_IDS` | *(empty = any)* | Optional channel allowlist (outside existing workflow threads; `@mention` bypasses) |
| `AGY_BIN` | `agy` | Binary name or path for Antigravity CLI |
| `AGY_MODEL` | *(blank = default)* | Optional model override (pick from `agy models`) |
| `AGY_EFFORT` | `low` | Reasoning effort (`none`, `low`, `medium`, `high`) |
| `AGY_TIMEOUT_SECONDS` | `60` | Subprocess timeout for each LLM call |
| `AGY_HISTORY_LIMIT` | `12` | Recent messages fed into context per channel (`0` disables history) |
| `DATABASE_PATH` | `data/agent.db` | Path to SQLite DB (`/app/data/agent.db` in Docker) |
| `SCHEDULER_POLL_SECONDS` | `15` | How often `JobScheduler` checks SQLite for due jobs |
| `DEFAULT_INTERVAL_MINUTES` | `30` | Default poll frequency for new jobs (hard floor: `5` min) |
| `LOG_LEVEL` | `INFO` | Python logging level |

### `src/personal_agent/bot.py` — Thin Discord Transport Adapter
`PersonalAgentBot(discord.Client)` owns **only Discord I/O**:
- **Lifecycle:** `setup_hook()` starts `JobScheduler`; `close()` stops the scheduler (cancelling active job tasks), closes `LLMRouter`, and closes SQLite.
- **Access & Routing (`on_message`):**
  1. Ignores bot accounts and users not in `ALLOWED_USER_IDS`.
  2. `_extract_content()` trims empty messages (logging a hint about Message Content Intent) and strips leading `<@bot_id>` mentions.
  3. Checks if `message.channel` is a workflow thread via `db.get_job_by_thread(channel.id)`.
  4. `_is_channel_allowed()` allows replies inside known workflow threads automatically, otherwise checks `ALLOWED_CHANNEL_IDS` or an explicit `@mention`.
  5. `!` messages go straight to `parse_bang_command()`; plain English acquires `_channel_locks[channel.id]` (preventing overlapping LLM turns in the same thread), shows typing, calls `_ask_llm()`, and dispatches.
- **Thread & Embed Handling:**
  - `_create_job()` creates a public thread (`Watch: <job_name>`, 7-day auto-archive with fallback), inserts the job into SQLite, posts the summary, and calls `scheduler.trigger_job(job.id)` so the baseline scan runs in the background without blocking Discord.
  - `_resolve_target_channel()` fetches and auto-unarchives archived threads before posting alerts.
  - `_handle_job_result()` caps alerts at `MAX_NOTIFICATIONS_PER_RUN = 15` and sends them in Discord's 10-embed chunks.
  - `_handle_job_error()` and `_handle_job_recovery()` post clean state-change messages (first failure, auto-pause, or recovery).

### `src/personal_agent/controller.py` — Core Workflow Logic
Completely decoupled from `discord.py`:
- **`parse_bang_command(content, thread_job_id)`:** Splits local commands (`!help`, `!status`, `!reset`) from workflow actions (`!jobs`, `!check`, `!pause`, `!resume`, `!delete`) and converts workflow commands into canonical `AgentDecision` objects.
- **`WorkflowController.handle_decision(decision, thread_job) -> ActionOutcome`:** Single source of truth for executing `chat`, `list_jobs`, `create_job`, `update_job`, `pause_job`, `resume_job`, `delete_job`, and `run_now`.
  - `_prepare_create_job()` verifies the skill exists, validates its config via `skill.validate_config()`, and returns a `CreateJobSpec` for `bot.py`.
  - `_apply_update_job()` merges partial config updates into the existing JSON config (setting any key to `null` removes it), re-validates with the skill, and persists via `db.update_job()`.
- **Formatters:** `format_jobs_list()`, `format_status()`, `format_provider_note()`, and `chunk_text(text, limit=1950)`.

### `src/personal_agent/llm.py` — Antigravity CLI (`agy`) Backend
Stateless, headless CLI integration—no persistent daemon to crash or desync:
- **`build_prompt(...)`:** Builds one self-contained prompt containing the `ActionName` JSON schema, behavioral rules, all registered skill `prompt_spec`s, all existing jobs, up to 30 most-recently-seen `thread_items` (when inside a workflow thread), and recent `chat_messages` history from SQLite.
- **`LLMRouter._run_agy(prompt)`:** Spawns:
  ```bash
  agy -p <prompt> --output-format json --mode plan --disable-slash-commands --print-timeout <N>s [--model ...] [--effort ...]
  ```
  with `stdin=DEVNULL` and an outer `asyncio.wait_for(..., timeout + 10s)` that kills hung processes and surfaces partial stderr/stdout.
- **Robust JSON Extraction (`extract_json_object` & `_unwrap_envelope`):** Scans for JSON objects with `json.JSONDecoder.raw_decode` and unwraps `agy`'s output envelope (`structured_output`, `response`, or `result`) while surfacing non-`OK`/`SUCCESS` status errors.
- **`_parse_decision(...)`:** Safely normalizes invalid action names to `"chat"`, casts numeric IDs/intervals, and floors `interval_minutes` at `5`.
- **`status()`:** Uses `shutil.which(self.settings.agy_bin)` so `!status` immediately tells you if `agy` is missing from `PATH`.

### `src/personal_agent/db.py` — SQLite WAL Persistence
Single synchronous `sqlite3` connection (`PRAGMA foreign_keys = ON`, `PRAGMA journal_mode = WAL`) with three tables:
1. **`jobs`:** Stores `id`, `name`, `skill`, `config_json`, `interval_minutes`, `channel_id`, `thread_id` (unique partial index), `enabled`, `initialized`, `next_run_at`, `last_run_at`, `last_error`, `consecutive_failures`, timestamps. `_migrate_schema()` automatically adds `consecutive_failures` to pre-existing DBs.
2. **`seen_items`:** Stores `(job_id, item_key)` composite primary key with `ON DELETE CASCADE`, `title`, `url`, `price`, `location`, `extra_json`, `first_seen_at`, `last_seen_at`. `upsert_seen_items()` writes an entire scan in **one batched `executemany()` transaction**.
3. **`chat_messages`:** Stores rolling per-channel `user`/`model` turns. `append_chat_turn()` inserts both turns and prunes older rows beyond `max_messages` (`agy_history_limit * 2`) in one transaction.

**Subtle smart behavior in `update_job()`:** Resuming a paused job (`enabled=True`) or updating the config of a failing job (`consecutive_failures > 0`) automatically zeroes `consecutive_failures`, clears `last_error`, and sets `next_run_at = now` so the scheduler retries immediately.

### `src/personal_agent/scheduler.py` — Async Scheduler & Backoff
- **Poll Loop (`_loop`):** Wakes up every `poll_seconds` (min 2s), queries `db.get_due_jobs()`, and launches each due job via `trigger_job(job.id)`.
- **Overlap & Shutdown Safety:** `_running_jobs` prevents two runs of the same job from overlapping; `_job_tasks` tracks active background tasks so `stop()` cancels and awaits all of them cleanly.
- **Success & Recovery (`_run_reserved_job`):** Calls `await skill.run(job, self.db)`, marks the job initialized/clear via `db.mark_job_run()`, triggers `on_recovery` if `prev_failures > 0`, and passes the result to `on_result`.
- **Failure Backoff & Auto-Pause (`_record_failure`):**
  - `compute_backoff_minutes()` computes `interval * 2^(failures - 1)` plus `0–20%` random jitter, capped at `MAX_BACKOFF_MINUTES` (`24h`).
  - At `max_consecutive_failures` (default `5`), sets `disable=True` (auto-pauses the job).
  - Calls `on_error` **only on state transitions**: failure `#1` or when `auto_paused` flips to `True`. Failures #2–#4 retry quietly in the background.

### `src/personal_agent/skills/` — Plugin Layer & Craigslist Watcher
- **`skills/__init__.py`:** Defines the `Skill` protocol (`name`, `prompt_spec`, `validate_config`, `format_config`, `run`), `Notification`, `SkillRunResult`, `SkillRegistry`, and `create_default_registry()`.
- **`skills/craigslist.py`:**
  - `CraigslistConfig` dataclass validates either a direct `craigslist.org` `url` or a `subdomain` + 3-letter `category` (default `sss`), optional `query`, `min_price`/`max_price`, `postal`/`search_distance`, `notify_on` (`both`/`new`/`price_change`), and `price_drop_only`.
  - `fetch_listings()` fetches via `httpx.AsyncClient` (`20s` timeout) and runs a **4-tier parser fallback** (`_HTML_PARSERS`):
    1. `_parse_static_html` (`li.cl-static-search-result`)
    2. `_parse_json_ld` (`<script type="application/ld+json">` `ItemList`)
    3. `_parse_legacy_html` (`li.result-row`)
    4. `_parse_rss` (`<item>`)
  - Deduplicates listings by post ID (`cl:<digits>`), filters by price bounds, and persists all matches in one `db.upsert_seen_items()` call.
  - First run (`not job.initialized`) posts one quiet baseline embed with up to 10 sample links; subsequent runs diff against prior `seen_items` and emit `"new"` (green) or `"price_change"` (orange) notifications.

---

## 3. Owner's Playbook — Managing & Extending It Yourself

### Day-to-Day Operations (In Discord)
- `!status` — Quick health check: verifies `agy` binary path/model, active/paused/failing counts, next due job, and up to 5 recent errors.
- `!jobs` — Full list of all workflows, configs, thread links, and error counts.
- `!check [id]` — Trigger an immediate check (omit `id` inside a workflow thread).
- `!pause [id]` / `!resume [id]` — Pause or resume; `!resume` also clears consecutive failure counters and schedules an immediate run.
- `!delete [id]` — Deletes the job (and cascades removal of all its `seen_items`).
- `!reset` — Clears recent `chat_messages` memory for the current channel/thread if the LLM gets stuck on earlier context.

### Running & Deploying
- **Local dev:** `uv run python -m personal_agent`
- **Native Debian service (`deploy/personal-agent.service`):** Recommended fallback if `agy` ever hits daemon-socket issues inside Docker. Copy to `~/.config/systemd/user/`, then `systemctl --user daemon-reload && systemctl --user enable --now personal-agent.service` (`journalctl --user -u personal-agent -f` for logs).
- **Docker / Coolify (`Dockerfile` & `docker-compose.yml`):**
  - Leave Coolify **Domains/Ports empty** and **disable HTTP healthchecks** (outbound Discord WebSocket only).
  - Required 3 bind mounts/volumes:
    1. `/app/data` (SQLite persistence)
    2. `/home/mika/.local/bin/agy` → `/usr/local/bin/agy` (read-only)
    3. `/home/mika/.gemini/antigravity-cli` → `/root/.gemini/antigravity-cli` (read-write, shares Google AI Pro auth)
  - Pushes to `main` auto-deploy via `.github/workflows/deploy.yml` (CI → Tailscale OAuth → Coolify `/api/v1/deploy`).
  - **Rule of thumb:** Never run a local copy while Coolify/systemd is running—two processes sharing one Discord bot token will double-handle messages and race on SQLite.

### Backing Up or Inspecting SQLite
Because SQLite runs in WAL mode, use SQLite's online backup command rather than raw `cp` while running:
```bash
sqlite3 data/agent.db ".backup data/agent-backup.db"
sqlite3 data/agent.db "SELECT id, name, enabled, consecutive_failures, next_run_at, last_error FROM jobs;"
```

### How to Add a New Skill (Step-by-Step)
1. Create `src/personal_agent/skills/<skill_name>.py` implementing the `Skill` protocol:
   - `name = "<skill_name>"`
   - `prompt_spec = """..."""` — describe every JSON config field clearly; this is injected directly into the LLM prompt.
   - `validate_config(self, config: dict) -> dict` — normalize defaults and raise `ValueError` with a user-friendly hint when required info is missing.
   - `format_config(self, config: dict) -> str` — single-line summary shown in `!jobs` and thread headers.
   - `async def run(self, job: Job, db: Database) -> SkillRunResult` — fetch data, call `db.upsert_seen_items(...)`, return a quiet baseline summary if `not job.initialized`, otherwise diff and return `Notification` items.
2. Register it in `create_default_registry()` inside `src/personal_agent/skills/__init__.py`.
3. Restart the bot. Natural-language creation, editing, thread listing Q&A, scheduling, and backoff all work automatically—no edits needed in `bot.py`, `controller.py`, `llm.py`, or `scheduler.py`.

### How to Add a New Action or Tune Knobs
- **Change LLM model / latency:** Edit `AGY_MODEL`, `AGY_EFFORT`, `AGY_TIMEOUT_SECONDS`, or `AGY_HISTORY_LIMIT` in `.env` / Coolify env vars.
- **Tweak LLM rules:** Edit `build_prompt()` in `src/personal_agent/llm.py`.
- **Add a new action:** Add the literal to `ActionName` in `llm.py`, add the handler branch in `WorkflowController.handle_decision()` in `controller.py`, and optionally add a `!` alias in `_BANG_TO_ACTION`.
- **Key hardcoded constants:**
  - Minimum interval floor (`5` min): `config.py`, `db.py`, `llm.py`
  - Auto-pause threshold (`5` failures) & backoff cap (`24h`): `scheduler.py`
  - Alert cap per run (`15` embeds) & embed styling: `bot.py`
  - Listings shown to LLM (`30` most recent): `_format_context_block()` in `llm.py`
  - Craigslist HTTP timeout (`20s`) & parsers: `skills/craigslist.py`

### Quick Troubleshooting Checklist

| Symptom | Where to Look & How to Fix |
|---|---|
| `!status` shows `binary not found` or `agy CLI failed` | Check Docker bind mounts (`/usr/local/bin/agy` + `/root/.gemini/antigravity-cli`) and run `agy usage` on the host. If `agy` daemon sockets fail in Docker, switch to `deploy/personal-agent.service`. |
| Bot ignores messages | Check logs for `ALLOWED_USER_IDS` / `ALLOWED_CHANNEL_IDS` skips; verify **Message Content Intent** is enabled in the Discord Developer Portal. |
| Workflow created without a thread | Verify bot permissions (`Create Public Threads`, `Send Messages in Threads`, `Manage Threads`) and send the prompt in a server text channel rather than a DM. |
| Craigslist suddenly tracks 0 items | Craigslist markup changed—inspect `_HTML_PARSERS` in `src/personal_agent/skills/craigslist.py` and verify the search URL in a browser. |
| Job auto-paused after 5 errors | Run `!status` to inspect `last_error`. Fix the config (e.g. bad URL/subdomain) in the thread—which auto-resets failures—or send `!resume` once the upstream site recovers. |
