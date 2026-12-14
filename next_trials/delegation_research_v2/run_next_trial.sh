#!/usr/bin/env bash
set -euo pipefail
TRIAL_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "${TRIAL_ROOT}"
if [[ $# -eq 0 ]]; then set -- plan; fi
exec python scripts/run_router_trial.py "$@"
