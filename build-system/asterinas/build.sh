#!/bin/bash
# Build the Asterinas kernel inside its official Docker dev container.
set -euo pipefail

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"

trap cleanup EXIT

check_docker
check_asterinas
ensure_dirs

LOG_FILE="${OUTPUT_DIR}/build-$(now).log"

echo "Building Asterinas kernel using ${IMAGE_TAG}..."
echo "Build log: ${LOG_FILE}"

if ! run_in_container "make kernel" >"${LOG_FILE}" 2>&1; then
    echo "Error: kernel build failed. See ${LOG_FILE}" >&2
    exit 1
fi

fix_ownership

KERNEL_ELF="${ASTERINAS_DIR}/target/osdk/asterinas-osdk-bin.elf"
if [[ -f "${KERNEL_ELF}" ]]; then
    cp "${KERNEL_ELF}" "${OUTPUT_DIR}/asterinas-kernel.elf"
    echo "Output: ${OUTPUT_DIR}/asterinas-kernel.elf"
fi

echo "Asterinas kernel build complete."
