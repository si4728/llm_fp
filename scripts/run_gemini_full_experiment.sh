#!/usr/bin/env bash
set -Eeuo pipefail

# Full A-D Gemini experiment with free-tier pacing handled by src/backend.py.
# Usage: scripts/run_gemini_full_experiment.sh [suffix] [repeats]

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUN_SUFFIX="${1:-full-rpm10-v1}"
REPEATS="${2:-5}"
GROUP_COOLDOWN_SECONDS="${GEMINI_GROUP_COOLDOWN_SECONDS:-6}"
LOG_DIR="${PROJECT_DIR}/results/logs"
LOG_FILE="${LOG_DIR}/gemini-${RUN_SUFFIX}.log"

if [[ ! "${REPEATS}" =~ ^[1-9][0-9]*$ ]]; then
  echo "ERROR: repeats must be a positive integer." >&2
  exit 2
fi

if [[ -z "${GEMINI_API_KEY:-}" && -z "${GOOGLE_API_KEY:-}" ]]; then
  echo "BLOCKED: set GEMINI_API_KEY (preferred) or GOOGLE_API_KEY in this terminal." >&2
  exit 2
fi

mkdir -p "${LOG_DIR}"
cd "${PROJECT_DIR}"

log() {
  printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M:%S %Z')" "$*" | tee -a "${LOG_FILE}"
}

log "Gemini full experiment start: suffix=${RUN_SUFFIX}, repeats=${REPEATS}, rpm=10"

# Fail before a long experiment if credentials or model access are unavailable.
python scripts/test_gemini_connection.py --model gemini-3.5-flash-lite 2>&1 | tee -a "${LOG_FILE}"

for group in A B C D; do
  log "Group ${group} start"
  python scripts/run_gemini_experiment.py \
    --groups "${group}" \
    --repeats "${REPEATS}" \
    --execute \
    --run-suffix "${RUN_SUFFIX}" 2>&1 | tee -a "${LOG_FILE}"
  log "Group ${group} complete"

  if [[ "${group}" != "D" ]]; then
    log "Cooldown ${GROUP_COOLDOWN_SECONDS}s before next group"
    sleep "${GROUP_COOLDOWN_SECONDS}"
  fi
done

log "Gemini full experiment complete"
log "Raw results: ${PROJECT_DIR}/results/raw"
log "Execution log: ${LOG_FILE}"
