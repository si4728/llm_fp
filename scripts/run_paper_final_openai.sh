#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "${SCRIPT_DIR}/.."
if [[ $# -eq 0 ]]; then set -- plan; fi
exec python scripts/run_paper_final_openai.py "$@"
