#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOG_DIR="${PROJECT_DIR}/logs"
mkdir -p "${LOG_DIR}"

DATE_STR="$(date +%Y-%m-%d)"
LOG_FILE="${LOG_DIR}/${DATE_STR}.log"

PROMPT="Follow the daily-report skill (.agents/skills/daily-report/SKILL.md) to generate today's HTML daily report (${DATE_STR}) from config/sources.json plus newly discovered high-signal resources, save it to site/reports/${DATE_STR}.html, and rebuild the site index with python3 scripts/build_index.py."

cd "${PROJECT_DIR}"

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

echo "[$(date -Is)] Starting daily report generation..." | tee -a "${LOG_FILE}"
agy "${ARGS[@]}" 2>&1 | tee -a "${LOG_FILE}"
echo "[$(date -Is)] Finished daily report generation." | tee -a "${LOG_FILE}"
