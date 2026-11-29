#!/bin/bash
# Boot the built Asterinas kernel in QEMU.
set -euo pipefail

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"

trap cleanup EXIT

check_docker
check_asterinas
ensure_dirs

LOG_FILE="${OUTPUT_DIR}/run-$(now).log"

echo "Booting Asterinas kernel using ${IMAGE_TAG}..."
echo "Run log: ${LOG_FILE}"

run_in_container "make run_kernel" 2>&1 | tee "${LOG_FILE}"
