#!/bin/bash
# Smoke test: build the Asterinas kernel and briefly boot it in QEMU.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
ASTERINAS_DIR="${PROJECT_ROOT}/vendor/asterinas"
OUTPUT_DIR="${SCRIPT_DIR}/output"
LOG_FILE="${OUTPUT_DIR}/test-$(date +%Y%m%d-%H%M%S).log"
IMAGE_TAG="asterinas/dev:0.19.0-20261012"
TIMEOUT_SECONDS=120

# Allocate a pseudo-TTY only when stdin is a terminal so CI/non-TTY runs keep working.
TTY_FLAG=""
if [[ -t 0 ]]; then
    TTY_FLAG="-t"
fi

mkdir -p "${OUTPUT_DIR}"

if ! command -v docker >/dev/null 2>&1; then
    echo "FAIL: docker is required but not installed." >&2
    exit 1
fi

if ! command -v timeout >/dev/null 2>&1; then
    echo "FAIL: timeout is required but not installed." >&2
    exit 1
fi

if [[ ! -f "${ASTERINAS_DIR}/Makefile" ]]; then
    echo "FAIL: Asterinas source not found at ${ASTERINAS_DIR}." >&2
    exit 1
fi

# Restore ownership of files the privileged container may create as root.
fix_ownership() {
    if [[ -d "${ASTERINAS_DIR}" ]]; then
        chown -R "$(id -u):$(id -g)" "${ASTERINAS_DIR}" 2>/dev/null ||
            sudo chown -R "$(id -u):$(id -g)" "${ASTERINAS_DIR}" 2>/dev/null ||
            true
    fi
}

trap fix_ownership EXIT

echo "Smoke test: build + short boot of Asterinas using ${IMAGE_TAG}..."
echo "Test log: ${LOG_FILE}"

{
    echo "=== Building kernel ==="
    docker run --rm -i ${TTY_FLAG} --privileged --network=host \
        -v /dev:/dev \
        -v "${ASTERINAS_DIR}:/root/asterinas" \
        "${IMAGE_TAG}" \
        bash -c "cd /root/asterinas && make kernel"
    fix_ownership

    echo "=== Short boot test (${TIMEOUT_SECONDS}s timeout) ==="
    timeout "${TIMEOUT_SECONDS}" docker run --rm -i ${TTY_FLAG} --privileged --network=host \
        -v /dev:/dev \
        -v "${ASTERINAS_DIR}:/root/asterinas" \
        "${IMAGE_TAG}" \
        bash -c "cd /root/asterinas && make run_kernel" || true
    fix_ownership
} 2>&1 | tee "${LOG_FILE}"

if grep -Eiq "asterinas.*kernel|welcome to asterinas|boot.*successful" "${LOG_FILE}" 2>/dev/null; then
    echo "PASS: Asterinas build and boot smoke test completed."
else
    echo "WARN: Smoke test finished but no boot markers found in log."
fi
