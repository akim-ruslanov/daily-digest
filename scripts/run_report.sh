#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOG_DIR="${PROJECT_DIR}/logs"
SNAPSHOT_DIR="${PROJECT_DIR}/data/snapshots"
REPORTS_DIR="${PROJECT_DIR}/data/reports"
mkdir -p "${LOG_DIR}" "${SNAPSHOT_DIR}" "${REPORTS_DIR}"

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
SNAPSHOT_FILE="${SNAPSHOT_DIR}/${DATE_STR}.json"
TMP_REPORT="${REPORTS_DIR}/.${DATE_STR}.md.tmp"
FINAL_REPORT="${REPORTS_DIR}/${DATE_STR}.md"
BACKEND="${DAILY_REPORT_BACKEND:-agy_cli}"

cleanup() {
  rm -f "${TMP_REPORT}"
}
trap cleanup EXIT

log() {
  echo "[$(date -Is)] $*" | tee -a "${LOG_FILE}"
}

if [[ -n "${SYNC_NOTE}" ]]; then
  log "Git sync: ${SYNC_NOTE}"
fi

# Stage 1: Deterministic source fetch (zero LLM)
log "Stage 1: Fetching configured sources -> ${SNAPSHOT_FILE}"
python3 scripts/fetch_sources.py --out "${SNAPSHOT_FILE}" 2>&1 | tee -a "${LOG_FILE}"

# Stage 2: Agent-agnostic brief synthesis (agy_cli | gemini_api | openai_compat)
GEN_ARGS=(
  scripts/generate_brief.py
  --snapshot "${SNAPSHOT_FILE}"
  --out "${TMP_REPORT}"
  --backend "${BACKEND}"
)

log "Stage 2: Generating briefing via backend=${BACKEND}..."
python3 "${GEN_ARGS[@]}" 2>&1 | tee -a "${LOG_FILE}"

# Stage 3: Strict validation with 1 automatic self-repair pass on schema error
log "Stage 3: Validating staged briefing..."
set +e
VAL_OUTPUT="$(python3 scripts/build_site.py --file "${TMP_REPORT}" --expected-date "${DATE_STR}" 2>&1)"
VAL_STATUS=$?
set -e
echo "${VAL_OUTPUT}" | tee -a "${LOG_FILE}"

if [[ "${VAL_STATUS}" -ne 0 ]]; then
  log "Validation failed; attempting 1 automatic repair pass..."
  python3 "${GEN_ARGS[@]}" \
    --previous-draft "${TMP_REPORT}" \
    --repair-error "${VAL_OUTPUT}" 2>&1 | tee -a "${LOG_FILE}"
  python3 scripts/build_site.py --file "${TMP_REPORT}" --expected-date "${DATE_STR}" 2>&1 | tee -a "${LOG_FILE}"
fi

# Atomic publish so a failed run never overwrites an existing report
mv -f "${TMP_REPORT}" "${FINAL_REPORT}"
python3 scripts/build_site.py 2>&1 | tee -a "${LOG_FILE}"
log "Published ${FINAL_REPORT} successfully."
