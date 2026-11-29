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
mkdir -p "${CACHE_DIR}/rustup" "${CACHE_DIR}/cargo"

echo "Booting Asterinas kernel using ${IMAGE_TAG}..."
echo "Run log: ${LOG_FILE}"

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
    -v "${CACHE_DIR}/cargo:/root/.cargo" \
    -v "${ASTERINAS_DIR}:/root/asterinas" \
    "${IMAGE_TAG}" \
    bash -c "rustup toolchain install ${RUST_TOOLCHAIN} --component rust-src,rustc-dev,llvm-tools-preview --target x86_64-unknown-none,riscv64imac-unknown-none-elf,loongarch64-unknown-none-softfloat,aarch64-unknown-none-softfloat && export RUSTUP_TOOLCHAIN=${RUST_TOOLCHAIN} && cd /root/asterinas && make run_kernel" 2>&1 | tee "${LOG_FILE}"

# The privileged container runs as root and may leave root-owned files in the
# Asterinas build tree. Restore ownership so local builds can keep working.
if [[ -d "${ASTERINAS_DIR}" ]]; then
    OWNER_CMD=("chown" "-R" "$(id -u):$(id -g)" "${ASTERINAS_DIR}/target" "${ASTERINAS_DIR}/build")
    if command -v sudo >/dev/null 2>&1; then
        sudo "${OWNER_CMD[@]}" || true
    else
        "${OWNER_CMD[@]}" || true
    fi
fi
