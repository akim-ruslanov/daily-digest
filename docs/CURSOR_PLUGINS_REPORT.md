# Cursor Plugins Deep Dive: `cursor-team-kit` & `pstack`

Source: [github.com/cursor/plugins](https://github.com/cursor/plugins) (inspected `2026-12-08`).

Both plugins live in Cursor's official plugin catalog and complement each other:
- **`cursor-team-kit`** (18 skills, 2 agents, 2 rules): plug-and-play **operational hands** for Git/GitHub PR hygiene, CI loops, local CLI/UI harnesses, Playwright smoke tests, and commit recaps.
- **`pstack`** (63 skills = 36 workflow skills + 24 `principle-*` skills + 3 `benny` automation skills, plus 2 agents & 22 playbooks): Lauren Tan (`@poteto`)'s **engineering brain** for deep-first architecture, multi-model adversarial review, formal verification, and structural anti-slop guardrails.

```mermaid
flowchart LR
    subgraph P["pstack (Engineering Brain — 63 skills)"]
        PM["/poteto-mode\n(22 playbooks)"] --> P1["Understand & Design\nhow • why • teach • architect • figure-it-out"]
        PM --> P2["Parallel & Review\nswarm • arena • interrogate • blast-radius"]
        PM --> P3["Proof & Guardrails\ncorrect • no-prose • statechart • create-*-verification-skill"]
        PM --> P4["24 principle-* micro-skills\n+ Benny Slack automations"]
    end
    subgraph C["cursor-team-kit (Execution Hands — 18 skills)"]
        C1["PR & Git\nnew-branch-and-pr • review-and-ship • make-pr-easy-to-review • get-pr-comments • fix-merge-conflicts"]
        C2["CI & Quality\nloop-on-ci • fix-ci • check-compiler-errors • deslop • thermo-nuclear-code-quality-review"]
        C3["Local Harnesses & Recaps\nverify-this • control-cli • control-ui • run-smoke-tests • pr-review-canvas • weekly-review"]
    end
    P -. "invokes for cleanup\n& local harnesses" .-> C
```

---

## 1. `cursor-team-kit` — Complete Inventory

Install in Cursor: `/add-plugin cursor-team-kit` ([source](https://github.com/cursor/plugins/tree/main/cursor-team-kit))

### Skills (18)

| Category | Skill | What It Does |
|---|---|---|
| **PR & Git** | `new-branch-and-pr` | Create a fresh branch, complete work, and open a PR |
| | `review-and-ship` | Audit branch for bugs, intent fit, and tests; commit focused work; open/update PR |
| | `make-pr-easy-to-review` | Clean noisy commit history, sharpen PR description, add reviewer guidance (zero behavior change) |
| | `get-pr-comments` | Fetch and summarize review comments from the active PR |
| | `fix-merge-conflicts` | Resolve merge conflicts non-interactively, verify build/tests, summarize decisions |
| **CI & Quality** | `loop-on-ci` | Poll `gh pr checks` and iterate fixes until CI is green |
| | `fix-ci` | Find failing PR checks, inspect logs/external links, apply focused fixes |
| | `check-compiler-errors` | Run compile and type-check commands and report failures |
| | `deslop` | Remove AI-generated code slop and clean up code style |
| | `thermo-nuclear-code-quality-review` | Harsh maintainability audit (abstraction quality, 1k-line rule, spaghetti conditionals, boundaries) |
| **Verification & Harnesses** | `verify-this` | Restate a claim falsifiably, capture baseline vs. treatment artifacts, return `VERIFIED` / `NOT VERIFIED` / `INCONCLUSIVE` |
| | `control-cli` | Build/adapt a local harness to drive, inspect, and profile interactive CLIs or TUIs |
| | `control-ui` | Build/adapt a local browser/CDP harness for web, IDE, or Electron screenshots, a11y snapshots, and perf |
| | `run-smoke-tests` | Run Playwright smoke tests, debug failures, and verify fixes |
| | `pr-review-canvas` | Fetch a PR via `gh` and render an interactive HTML diff walkthrough (core vs. mechanical + moved-code detection) |
| **Recaps & Meta** | `what-did-i-get-done` | Summarize authored commits over a custom timeframe |
| | `weekly-review` | Weekly synthesis split into bugfix, tech debt, and net-new highlights |
| | `workflow-from-chats` | Extract durable working preferences from recent Cursor chats into skills, rules, or docs |

### Agents & Rules
- **Agents:** `ci-watcher` (monitors GitHub Actions pass/fail), `thermo-nuclear-code-quality-review` (Task subagent running the strict rubric).
- **Rules:** `typescript-exhaustive-switch` (exhaustive union/enum switches), `no-inline-imports` (top-level imports only).

---

## 2. `pstack` — Complete Inventory

Install in Cursor: `/add-plugin pstack` (also ships a generated Claude Code adapter in `harness/pstack/`). ([source](https://github.com/cursor/plugins/tree/main/pstack))

### Core & Workflow Skills (36)

| Category | Skill | What It Does |
|---|---|---|
| **Orchestration & Parallelism** | `poteto-mode` | Main entry point: routes across 22 task playbooks, delegates to `poteto-agent`, pulls in specialist skills |
| | `setup-pstack` | Configure models per role & reasoning budget (default multi-model panel: Opus 5.5 / Fable 5.2 / Gemini 4 Neon) |
| | `poteto-help` | Interactive guide to picking the right skill, playbook, or principle |
| | `swarm` | Fan out N parallel workers, drain them, return one consolidated report |
| | `arena` | Run N parallel candidates on one brief, pick a base, graft the strongest parts of losers into it |
| **Understand & Design** | `how` | Code walkthroughs, subsystem architecture, runtime flow, placement/ownership/layering questions |
| | `why` | Cited design rationale, regressions, postmortems, data-backed thresholds |
| | `teach` | Runs `how` + `why` and weaves them into one plain-English explanation |
| | `architect` | Sketch types, signatures, and module structure before coding and stay in the loop during implementation |
| | `figure-it-out` | Auditable hypothesis-loop playbook for large migrations or multi-part ambiguous work |
| | `sharpen` | Make a task deeper (not bigger) and rewrite the prompt |
| | `reframe` | Borrow expert vocabulary from neighboring fields that solved the same problem |
| | `in-your-own-words` | Restate the user's goals and problem in plain words before starting |
| **Verification & Formal Methods** | `interrogate` | Multi-model adversarial review where only findings proven by an actual run survive |
| | `blast-radius` | Check what a change could break outside the diff and prove safety by executing real code |
| | `benchmark-checklist` | Vet perf numbers (limiter, tuning, limits, errors, repeatability, relevance, actual work) |
| | `tdd` | Strict TDD only when requested or when there is a cheap obvious local test target |
| | `create-verification-skill` | Generate a repo-local skill that drives your app end-to-end like a real user |
| | `maintain-verification-skill` | Audit a repo's verification skill & feature map against live source + live session |
| | `create-formal-verification-skill` | Generate a repo-local formal verification skill (TLA+, Lean 4, etc.) for races/state machines/parsers |
| | `maintain-formal-verification-skill` | Re-sync formal models/proofs after code changes and distinguish model drift from real bugs |
| | `statechart` | Run TLC on TLA+ or check Lean 4 proofs and render Mermaid lemma/proof/bug-path graphs |
| **Guardrails, Hygiene & Meta** | `correct` | Make repeated agent mistakes impossible (architecture → types → lint → test → docs last), proven against past bugs |
| | `no-prose` | Replace agent-facing prose rules with code/types/lints and prune remaining text via blinded ablation |
| | `no-comments` | Spawn `comment-sicko` agent to delete comment clutter and workaround code |
| | `unslop` | Cut AI writing tells from any prose |
| | `technical-writing` | Diátaxis structure + Google developer style + STE + Global English |
| | `typescript-best-practices` | Opinionated TypeScript engineering patterns |
| | `reflect` | Mine the active transcript for durable learnings and edit an existing skill |
| | `automate-me` | Draft/refresh your own personal `-mode` skill from working preferences & transcripts |
| | `make-bot-ui` | Build a webhook-driven custom UI exposed on Tailscale |
| **Continuity & Async** | `recall` | Reconstruct recent working context from chat history, live state, and shared records |
| | `ketchup` | Plain-English catch-up of changes since your last message + pending decisions |
| | `ketchup-video` | Video-of-slides catch-up with waiting calls listed beneath |
| | `bro` | Restate the last message in zero-jargon human language |
| | `show-me-your-work` | TSV decision log (what, why, evidence, result) for long or unattended runs |

### 24 Composable `principle-*` Skills
Loaded situationally by playbooks and subagents:
- **Proof & Debugging:** `prove-it-works`, `explain-the-number`, `fix-root-causes`, `attack-the-premise`, `test-behavior-not-implementation`
- **Design & Types:** `foundational-thinking`, `model-the-domain`, `boundary-discipline`, `type-system-discipline`, `exhaust-the-design-space`, `redesign-from-first-principles`, `experience-first`
- **Simplicity & Migrations:** `subtract-before-you-add`, `laziness-protocol`, `minimize-reader-load`, `migrate-callers-then-delete-legacy-apis`, `outcome-oriented-execution`, `sequence-verifiable-units`
- **Agent Leverage & Concurrency:** `build-the-lever`, `encode-lessons-in-structure`, `guard-the-context-window`, `make-operations-idempotent`, `separate-before-serializing-shared-state`, `never-block-on-the-human`

### Agents & Benny Automations
- **Agents:** `poteto-agent` (delegate subagent for `/poteto-mode` runs), `comment-sicko` (ruthless comment/workaround deleter).
- **Benny (`automations/benny/`):** `setup-benny`, `triage-issue-reports` (evidence-backed Slack bug triage + tracker dedupe), `reproduce-and-fix-issues` (reproduce bugs via app-control adapter and open bounded draft PRs only after before/after proof).

---

## 3. Recommended Starter Subset & Patterns to Borrow for `agy`

- **Best 8 skills to start with:** `setup-pstack`, `poteto-mode`, `how`, `interrogate`, `correct` (`pstack`) + `verify-this`, `loop-on-ci`, `pr-review-canvas` (`cursor-team-kit`).
- **Top patterns to port into `.agents/skills/` for `agy`:**
  1. Separate `/how` (runtime architecture & ownership) from `/why` (cited design tradeoffs).
  2. Use `/correct`'s hierarchy: encode recurring agent mistakes into types/lints/tests rather than longer rules files.
  3. Require `/verify-this`-style baseline-vs-treatment proof before closing bugs.
  4. Keep a `/show-me-your-work` TSV decision trail for headless or overnight tasks.
