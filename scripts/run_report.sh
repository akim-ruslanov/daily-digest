#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOG_DIR="${PROJECT_DIR}/logs"
mkdir -p "${LOG_DIR}"

cd "${PROJECT_DIR}"

LOCK_FILE="${LOG_DIR}/.run_report.lock"
exec 9>"${LOCK_FILE}"
if ! flock -n 9; then
  echo "[$(date -Is)] Another daily report run is already in progress; skipping." >&2
  exit 0
fi

SYNC_NOTE=""
if [[ "${DAILY_REPORT_AUTO_PULL:-0}" == "1" ]] && git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  if git remote get-url origin >/dev/null 2>&1; then
    if git diff --quiet && git diff --cached --quiet; then
      SYNC_NOTE="$(git pull --ff-only origin main 2>&1 || true)"
    else
      SYNC_NOTE="Working tree has local tracked changes; skipped git pull."
    fi
  fi
fi

DATE_STR="$(python3 scripts/common.py --today)"
LOG_FILE="${LOG_DIR}/${DATE_STR}.log"

if [[ -n "${SYNC_NOTE}" ]]; then
  echo "[$(date -Is)] Git sync: ${SYNC_NOTE}" | tee -a "${LOG_FILE}"
fi

PROMPT="Follow the daily-report skill (.agents/skills/daily-report/SKILL.md) to generate today's structured daily report (${DATE_STR}) from config/sources.json plus newly discovered high-signal resources, save it to data/reports/${DATE_STR}.json, and rebuild the HTML site with python3 scripts/build_site.py."

ARGS=(
  -p "${PROMPT}"
  --print-timeout "${AGY_PRINT_TIMEOUT:-10m}"
  --output-format text
)

if [[ -n "${AGY_MODEL:-}" ]]; then
  ARGS+=(--model "${AGY_MODEL}")
fi

if [[ -n "${AGY_MODE:-}" ]]; then
  ARGS+=(--mode "${AGY_MODE}")
fi

# For unattended cron/systemd runs, set AGY_UNATTENDED=1 once you trust the workflow
# or configure scoped allowlists in ~/.gemini/antigravity-cli/settings.json.
if [[ "${AGY_UNATTENDED:-0}" == "1" ]]; then
  ARGS+=(--dangerously-skip-permissions)
fi

echo "[$(date -Is)] Starting daily report generation for ${DATE_STR}..." | tee -a "${LOG_FILE}"
set +e
agy "${ARGS[@]}" 2>&1 | tee -a "${LOG_FILE}"
STATUS="${PIPESTATUS[0]}"
set -e
echo "[$(date -Is)] Finished daily report generation (exit=${STATUS})." | tee -a "${LOG_FILE}"
exit "${STATUS}"
