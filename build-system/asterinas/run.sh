#!/bin/bash
# Boot the built Asterinas kernel in QEMU.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
ASTERINAS_DIR="${PROJECT_ROOT}/vendor/asterinas"
OUTPUT_DIR="${SCRIPT_DIR}/output"
CACHE_DIR="${SCRIPT_DIR}/.cache"
LOG_FILE="${OUTPUT_DIR}/run-$(date +%Y%m%d-%H%M%S).log"
IMAGE_TAG="asterinas/dev:0.19.0-20261012"
RUST_TOOLCHAIN="nightly-2026-10-15"

if ! command -v docker >/dev/null 2>&1; then
    echo "Error: docker is required but not installed." >&2
    exit 1
fi

if [[ ! -f "${ASTERINAS_DIR}/Makefile" ]]; then
    echo "Error: Asterinas source not found at ${ASTERINAS_DIR}." >&2
    exit 1
fi

mkdir -p "${OUTPUT_DIR}"
mkdir -p "${CACHE_DIR}/rustup" "${CACHE_DIR}/cargo/registry" "${CACHE_DIR}/cargo/git"

echo "Booting Asterinas kernel using ${IMAGE_TAG}..."
echo "Run log: ${LOG_FILE}"

# The privileged container runs as root and may leave root-owned files in the
# Asterinas build tree and local cache. Restore ownership on exit so local
# builds can keep working.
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

TTY_ARGS=()
if [[ -t 0 ]]; then
    TTY_ARGS=("-t")
fi

DOCKER_DEV_FLAGS=("--privileged" "--network=host")
if [[ -c /dev/kvm ]]; then
    DOCKER_DEV_FLAGS+=("-v" "/dev/kvm:/dev/kvm")
fi

docker run --rm -i "${TTY_ARGS[@]}" "${DOCKER_DEV_FLAGS[@]}" \
    -v "${CACHE_DIR}/rustup:/root/.rustup" \
    -v "${CACHE_DIR}/cargo/registry:/root/.cargo/registry" \
    -v "${CACHE_DIR}/cargo/git:/root/.cargo/git" \
    -v "${ASTERINAS_DIR}:/root/asterinas" \
    "${IMAGE_TAG}" \
    bash -c "/root/.cargo/bin/rustup toolchain install ${RUST_TOOLCHAIN} --component rust-src,rustc-dev,llvm-tools-preview --target x86_64-unknown-none,riscv64imac-unknown-none-elf,loongarch64-unknown-none-softfloat,aarch64-unknown-none-softfloat && export RUSTUP_TOOLCHAIN=${RUST_TOOLCHAIN} && cd /root/asterinas && make run_kernel" 2>&1 | tee "${LOG_FILE}"
