#!/bin/bash
# Smoke test: build and briefly boot the Asterinas kernel.
set -euo pipefail

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"

trap cleanup EXIT

check_docker
check_asterinas
ensure_dirs

if ! command -v timeout >/dev/null 2>&1; then
    echo "FAIL: timeout is required but not installed." >&2
    exit 1
fi

TIMEOUT_SECONDS=120
LOG_FILE="${OUTPUT_DIR}/test-$(now).log"

echo "Smoke test: build + short boot of Asterinas using ${IMAGE_TAG}..."
echo "Test log: ${LOG_FILE}"

# Use a single container invocation. `make run_kernel` depends on the kernel
# target, so this builds and boots in one pass. `run_in_container` is a shell
# function, so run it through a fresh bash that sources common.sh.
set +e
timeout "${TIMEOUT_SECONDS}" bash -c "
    source '${SCRIPT_DIR}/common.sh'
    trap cleanup EXIT
    run_in_container 'make run_kernel'
" >"${LOG_FILE}" 2>&1
BOOT_EXIT=$?
set -e

fix_ownership

# `make run_kernel` exits with an error when QEMU is killed by timeout, but the
# boot can still be successful. Check the serial output for known good markers.
MARKERS_RE="spawn the first kernel thread|initramfs is ready|running /init|presented by the asterinas developers"
if grep -Eiq "${MARKERS_RE}" "${LOG_FILE}" 2>/dev/null; then
    echo "PASS: Asterinas build and boot smoke test completed."
else
    if [[ ${BOOT_EXIT} -eq 124 ]]; then
        echo "FAIL: Smoke test timed out after ${TIMEOUT_SECONDS}s." >&2
    else
        echo "FAIL: Smoke test did not reach a successful boot (exit=${BOOT_EXIT})." >&2
    fi
    exit 1
fi
