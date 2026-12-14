#!/usr/bin/env bash
# Usage: bash scripts/download_qwen3_14b.sh [destination-directory]
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MODEL_DIR="${1:-$(dirname "${PROJECT_DIR}")/models}"
MODEL_NAME="Qwen3-14B-Q4_K_M.gguf"
MODEL_URL="https://huggingface.co/Qwen/Qwen3-14B-GGUF/resolve/main/${MODEL_NAME}"
EXPECTED_SHA256="500a8806e85ee9c83f3ae08420295592451379b4f8cf2d0f41c15dffeb6b81f0"

for tool in curl sha256sum flock; do
  command -v "${tool}" >/dev/null || { echo "ERROR: ${tool} is required." >&2; exit 1; }
done
mkdir -p "${MODEL_DIR}"
MODEL_DIR="$(cd "${MODEL_DIR}" && pwd)"
TARGET="${MODEL_DIR}/${MODEL_NAME}"
PARTIAL="${TARGET}.part"
exec 9>"${TARGET}.download.lock"
flock -n 9 || { echo "ERROR: another download is active." >&2; exit 1; }

verify() {
  printf '%s  %s\n' "${EXPECTED_SHA256}" "$1" | sha256sum --check --status
}

if [[ -e "${TARGET}" ]]; then
  echo "Checking existing model: ${TARGET}"
  if verify "${TARGET}"; then
    echo "Model already downloaded; SHA256 verified."
    exit 0
  fi
  echo "ERROR: existing model failed SHA256 verification; preserved without overwriting." >&2
  echo "Move it aside before downloading again." >&2
  exit 1
fi

echo "Downloading ${MODEL_NAME} (approximately 9 GB)"
echo "Destination: ${TARGET}"
echo "Interrupted downloads resume from the .part file when rerun."
curl --fail --location --show-error --progress-bar \
  --connect-timeout 30 --retry 5 --retry-delay 5 \
  --continue-at - --output "${PARTIAL}" "${MODEL_URL}"

echo "Verifying SHA256..."
if ! verify "${PARTIAL}"; then
  echo "ERROR: SHA256 mismatch. Partial file preserved: ${PARTIAL}" >&2
  echo "Move the .part file aside before restarting the download." >&2
  exit 1
fi
mv -n -- "${PARTIAL}" "${TARGET}"
echo "Ready: ${TARGET}"
