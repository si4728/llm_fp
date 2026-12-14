#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${PROJECT_ROOT}"

CASE_FILE="cases/delegation_evaluation_v1.json"
EXPECTED_SHA256="e3a8a2e522c25678953f3897737c5891222beb10d0ffa626e18f78d32d0da8fa"
RUN_SUFFIX="${RUN_SUFFIX:-paper-eval-v1}"
REPEATS="${REPEATS:-5}"

verify_dataset() {
  local actual
  actual="$(sha256sum "${CASE_FILE}" | awk '{print $1}')"
  if [[ "${actual}" != "${EXPECTED_SHA256}" ]]; then
    echo "ERROR: evaluation dataset hash mismatch" >&2
    echo "expected=${EXPECTED_SHA256}" >&2
    echo "actual=${actual}" >&2
    exit 2
  fi
}

status() {
  python - <<'PY'
from pathlib import Path

patterns = [
    "results/raw/*qwen2-5-3b-paper-eval-v1.jsonl",
    "results/raw/*qwen3-8b*q4-k-m*delegation_evaluation_v1-paper-eval-v1.jsonl",
    "results/raw/*qwen3-14b*q4-k-m*delegation_evaluation_v1-paper-eval-v1.jsonl",
    "results/raw/*gemini-3-5-flash-lite*delegation_evaluation_v1-paper-eval-v1.jsonl",
]
found = False
for pattern in patterns:
    for path in sorted(Path('.').glob(pattern)):
        found = True
        count = sum(1 for line in path.open(encoding='utf-8') if line.strip())
        print(f"{count:5d}  {path}")
if not found:
    print("No paper-evaluation result files yet.")
PY
}

plan() {
  python scripts/run_experiment_matrix.py \
    --groups A B \
    --only-model qwen2.5:3b \
    --case-file "${CASE_FILE}" \
    --repeats "${REPEATS}" \
    --run-suffix "${RUN_SUFFIX}"

  python scripts/run_qwen3_8b_experiment.py \
    --groups A B C D \
    --case-file "${CASE_FILE}" \
    --repeats "${REPEATS}" \
    --run-suffix "${RUN_SUFFIX}"

  python scripts/run_qwen3_14b_experiment.py \
    --groups A B C D \
    --case-file "${CASE_FILE}" \
    --repeats "${REPEATS}" \
    --run-suffix "${RUN_SUFFIX}"

  python scripts/run_gemini_experiment.py \
    --groups A B C D \
    --case-file "${CASE_FILE}" \
    --repeats "${REPEATS}" \
    --run-suffix "${RUN_SUFFIX}"
}

run_qwen25() {
  local exit_code=0
  python scripts/run_experiment_matrix.py \
    --groups A B \
    --only-model qwen2.5:3b \
    --case-file "${CASE_FILE}" \
    --repeats "${REPEATS}" \
    --run-suffix "${RUN_SUFFIX}" \
    --execute || exit_code=$?
  if [[ "${exit_code}" -eq 0 ]]; then
    return 0
  fi
  # run_experiment_matrix returns 2 when a quality gate fails, even if every
  # planned record was written successfully. A low score is an experimental
  # result and must not prevent `all` from continuing to the other models.
  local expected_count=$((90 * REPEATS))
  local a_result="results/raw/group-a-llm-only-001-qwen2-5-3b-${RUN_SUFFIX}.jsonl"
  local b_result="results/raw/group-b-tool-hybrid-001-qwen2-5-3b-${RUN_SUFFIX}.jsonl"
  if [[ "${exit_code}" -eq 2 \
        && -f "${a_result}" && -f "${b_result}" \
        && "$(wc -l < "${a_result}")" -ge "${expected_count}" \
        && "$(wc -l < "${b_result}")" -ge "${expected_count}" ]]; then
    echo "WARNING: Qwen2.5 execution completed, but one or more quality gates failed; continuing." >&2
    return 0
  fi
  return "${exit_code}"
}

run_qwen3() {
  python scripts/run_qwen3_8b_experiment.py \
    --groups A B C D \
    --case-file "${CASE_FILE}" \
    --repeats "${REPEATS}" \
    --run-suffix "${RUN_SUFFIX}" \
    --execute
}

run_qwen14() {
  python scripts/run_qwen3_14b_experiment.py \
    --groups A B C D \
    --case-file "${CASE_FILE}" \
    --repeats "${REPEATS}" \
    --run-suffix "${RUN_SUFFIX}" \
    --execute
}

run_gemini() {
  if [[ -z "${GEMINI_API_KEY:-}" && -z "${GOOGLE_API_KEY:-}" ]]; then
    echo "ERROR: set GEMINI_API_KEY or GOOGLE_API_KEY first" >&2
    exit 2
  fi
  python scripts/run_gemini_experiment.py \
    --groups A B C D \
    --case-file "${CASE_FILE}" \
    --repeats "${REPEATS}" \
    --run-suffix "${RUN_SUFFIX}" \
    --execute
}

usage() {
  cat <<'EOF'
Usage: scripts/run_paper_evaluation.sh COMMAND

Commands:
  plan      Print all planned runs without model calls
  status    Show current result-file line counts
  qwen25    Run/resume Qwen2.5 A/B (900 planned runs)
  qwen3     Run/resume Qwen3-8B A-D (2700 planned runs)
  qwen14    Run/resume Qwen3-14B A-D (2700 planned runs)
  gemini    Run/resume Gemini A-D (2700 planned runs)
  all       Run/resume qwen25, qwen3, qwen14, then gemini

Optional environment variables:
  REPEATS=5
  RUN_SUFFIX=paper-eval-v1

Successful records are skipped when the same command and suffix are reused.
Do not change RUN_SUFFIX when resuming an interrupted run.
EOF
}

verify_dataset

case "${1:-}" in
  plan) plan ;;
  status) status ;;
  qwen25) run_qwen25 ;;
  qwen3) run_qwen3 ;;
  qwen14) run_qwen14 ;;
  gemini) run_gemini ;;
  all)
    run_qwen25
    run_qwen3
    run_qwen14
    run_gemini
    ;;
  *) usage; exit 2 ;;
esac
