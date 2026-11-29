#!/bin/bash
# Run the Asterinas in-kernel test suite (cargo osdk test / make ktest).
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

# `make ktest` builds and boots a test image for each crate group. The full
# run is much longer than the smoke test.
TIMEOUT_SECONDS=${ASTERINAS_KTEST_TIMEOUT:-1800}
LOG_FILE="${OUTPUT_DIR}/kernel-test-$(now).log"

echo "Kernel test suite: running Asterinas in-kernel tests using ${IMAGE_TAG}..."
echo "Timeout: ${TIMEOUT_SECONDS}s"
echo "Test log: ${LOG_FILE}"

set +e
timeout "${TIMEOUT_SECONDS}" bash -c "
    source '${SCRIPT_DIR}/common.sh'
    trap cleanup EXIT
    run_in_container 'make ktest'
" >"${LOG_FILE}" 2>&1
TEST_EXIT=$?
set -e

fix_ownership

# Summarize per-crate results.
PASSED_COUNT=$(grep -E '^test result:' "${LOG_FILE}" 2>/dev/null | grep -oE '[0-9]+ passed' | awk '{s+=$1} END {print s+0}')
FAILED_COUNT=$(grep -E '^test result:' "${LOG_FILE}" 2>/dev/null | grep -oE '[0-9]+ failed' | awk '{s+=$1} END {print s+0}')

echo "Tests passed: ${PASSED_COUNT}"
echo "Tests failed: ${FAILED_COUNT}"

if [[ ${TEST_EXIT} -eq 124 ]]; then
    echo "FAIL: Kernel test suite timed out after ${TIMEOUT_SECONDS}s." >&2
    exit 1
fi

if grep -E '^test result:.*[1-9][0-9]* failed' "${LOG_FILE}" >/dev/null 2>&1; then
    echo "FAIL: One or more in-kernel test crates reported failures." >&2
    exit 1
fi

if ! grep -q 'All crates tested' "${LOG_FILE}" 2>/dev/null; then
    echo "FAIL: Kernel test suite did not report completion." >&2
    exit 1
fi

echo "PASS: Asterinas in-kernel test suite completed (${PASSED_COUNT} tests passed)."
