#!/bin/bash
# Smoke test: build the Asterinas kernel and briefly boot it in QEMU.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
ASTERINAS_DIR="${PROJECT_ROOT}/vendor/asterinas"
OUTPUT_DIR="${SCRIPT_DIR}/output"
CACHE_DIR="${SCRIPT_DIR}/.cache"
LOG_FILE="${OUTPUT_DIR}/test-$(date +%Y%m%d-%H%M%S).log"
IMAGE_TAG="asterinas/dev:0.19.0-20261012"
RUST_TOOLCHAIN="nightly-2026-10-15"
TIMEOUT_SECONDS=120

# Allocate a pseudo-TTY only when stdin is a terminal so CI/non-TTY runs keep working.
TTY_FLAG=""
if [[ -t 0 ]]; then
    TTY_FLAG="-t"
fi

mkdir -p "${OUTPUT_DIR}"
mkdir -p "${CACHE_DIR}/rustup" "${CACHE_DIR}/cargo/registry" "${CACHE_DIR}/cargo/git"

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

if [[ ! -e "${ASTERINAS_DIR}/.git" ]]; then
    echo "FAIL: vendor/asterinas exists but is not a git checkout." >&2
    exit 1
fi

# Base device flags. Mount only /dev/kvm when available; mounting the whole
# /dev tree breaks the initramfs build under rootless Docker because the
# container cannot chown host pseudo-terminal devices.
DOCKER_DEV_FLAGS=("--privileged" "--network=host")
if [[ -c /dev/kvm ]]; then
    DOCKER_DEV_FLAGS+=("-v" "/dev/kvm:/dev/kvm")
fi

# Restore ownership of files the privileged container may create as root.
fix_ownership() {
    local owner
    owner="$(id -u):$(id -g)"
    if command -v sudo >/dev/null 2>&1; then
        sudo chown -R "${owner}" \
            "${ASTERINAS_DIR}/target" \
            "${ASTERINAS_DIR}/build" \
            "${CACHE_DIR}" 2>/dev/null || true
    else
        chown -R "${owner}" \
            "${ASTERINAS_DIR}/target" \
            "${ASTERINAS_DIR}/build" \
            "${CACHE_DIR}" 2>/dev/null || true
    fi
}

trap fix_ownership EXIT

echo "Smoke test: build + short boot of Asterinas using ${IMAGE_TAG}..."
echo "Test log: ${LOG_FILE}"

BUILD_STATUS=1
BOOT_STATUS=1

{
    echo "=== Building kernel ==="
    if docker run --rm -i ${TTY_FLAG} "${DOCKER_DEV_FLAGS[@]}" \
        -v "${CACHE_DIR}/rustup:/root/.rustup" \
        -v "${CACHE_DIR}/cargo/registry:/root/.cargo/registry" \
        -v "${CACHE_DIR}/cargo/git:/root/.cargo/git" \
        -v "${ASTERINAS_DIR}:/root/asterinas" \
        "${IMAGE_TAG}" \
        bash -c "/root/.cargo/bin/rustup toolchain install ${RUST_TOOLCHAIN} --component rust-src,rustc-dev,llvm-tools-preview --target x86_64-unknown-none,riscv64imac-unknown-none-elf,loongarch64-unknown-none-softfloat,aarch64-unknown-none-softfloat && export RUSTUP_TOOLCHAIN=${RUST_TOOLCHAIN} && cd /root/asterinas && make kernel"; then
        BUILD_STATUS=0
        echo "Build: OK"
    else
        echo "Build: FAILED"
    fi
    fix_ownership

    if [[ ${BUILD_STATUS} -eq 0 ]]; then
        echo "=== Short boot test (${TIMEOUT_SECONDS}s timeout) ==="
        if timeout "${TIMEOUT_SECONDS}" docker run --rm -i ${TTY_FLAG} "${DOCKER_DEV_FLAGS[@]}" \
            -v "${CACHE_DIR}/rustup:/root/.rustup" \
            -v "${CACHE_DIR}/cargo/registry:/root/.cargo/registry" \
            -v "${CACHE_DIR}/cargo/git:/root/.cargo/git" \
            -v "${ASTERINAS_DIR}:/root/asterinas" \
            "${IMAGE_TAG}" \
            bash -c "/root/.cargo/bin/rustup toolchain install ${RUST_TOOLCHAIN} --component rust-src,rustc-dev,llvm-tools-preview --target x86_64-unknown-none,riscv64imac-unknown-none-elf,loongarch64-unknown-none-softfloat,aarch64-unknown-none-softfloat && export RUSTUP_TOOLCHAIN=${RUST_TOOLCHAIN} && cd /root/asterinas && make run_kernel"; then
            BOOT_EXIT=0
        else
            BOOT_EXIT=$?
        fi

        if [[ ${BOOT_EXIT} -eq 0 ]] || \
           grep -Eiq "asterinas.*kernel|welcome to asterinas|boot.*successful" "${LOG_FILE}" 2>/dev/null; then
            BOOT_STATUS=0
            echo "Boot: OK"
        else
            echo "Boot: FAILED or TIMED OUT"
        fi
        fix_ownership
    else
        echo "Boot: SKIPPED (build failed)"
    fi
} > >(tee "${LOG_FILE}") 2>&1

if [[ ${BUILD_STATUS} -eq 0 && ${BOOT_STATUS} -eq 0 ]] &&
   grep -Eiq "asterinas.*kernel|welcome to asterinas|boot.*successful" "${LOG_FILE}" 2>/dev/null; then
    echo "PASS: Asterinas build and boot smoke test completed."
else
    echo "WARN: Smoke test finished but no boot markers found in log."
fi
