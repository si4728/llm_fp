#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${PROJECT_ROOT}"

case "${1:-}" in
  run|resume|test|models)
    echo "Groq is reference-only. Use scripts/run_paper_final_openai.sh; no Groq calls made." >&2
    exit 2
    ;;
esac

CASE_FILE="cases/delegation_evaluation_v1.json"
EXPECTED_SHA256="e3a8a2e522c25678953f3897737c5891222beb10d0ffa626e18f78d32d0da8fa"
RUN_SUFFIX="${RUN_SUFFIX:-paper-eval-v1}"
REPEATS="${REPEATS:-5}"

actual="$(sha256sum "${CASE_FILE}" | awk '{print $1}')"
if [[ "${actual}" != "${EXPECTED_SHA256}" ]]; then
  echo "ERROR: evaluation dataset hash mismatch" >&2
  exit 2
fi

run_plan() {
  python scripts/run_groq_experiment.py --groups A B C D --case-file "${CASE_FILE}" --repeats "${REPEATS}" --run-suffix "${RUN_SUFFIX}"
}

run_experiment() {
  if [[ -z "${GROQ_API_KEY:-}" ]]; then
    echo "ERROR: set GROQ_API_KEY first" >&2
    exit 2
  fi
  python scripts/run_groq_experiment.py --groups A B C D --case-file "${CASE_FILE}" --repeats "${REPEATS}" --run-suffix "${RUN_SUFFIX}" --execute
}

status() {
  find results/raw -maxdepth 1 -type f -name '*groq*paper-eval-v1*.jsonl' -printf '%f\n' | sort | while read -r path; do
    printf '%5d  %s\n' "$(wc -l < "results/raw/${path}")" "results/raw/${path}"
  done
}

case "${1:-}" in
  plan) run_plan ;;
  run|resume) run_experiment ;;
  status) status ;;
  test) python scripts/test_groq_connection.py ;;
  models) python scripts/test_groq_connection.py --list-models ;;
  *) echo "Usage: scripts/run_groq_paper_evaluation.sh {plan|models|test|run|resume|status}"; exit 2 ;;
esac
