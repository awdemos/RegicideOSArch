#!/bin/bash
# Build the Asterinas kernel inside its official Docker dev container.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
ASTERINAS_DIR="${PROJECT_ROOT}/vendor/asterinas"
OUTPUT_DIR="${SCRIPT_DIR}/output"
CACHE_DIR="${SCRIPT_DIR}/.cache"
LOG_FILE="${OUTPUT_DIR}/build-$(date +%Y%m%d-%H%M%S).log"
IMAGE_TAG="asterinas/dev:0.19.0-20261012"
RUST_TOOLCHAIN="nightly-2026-10-15"

mkdir -p "${OUTPUT_DIR}"
mkdir -p "${CACHE_DIR}/rustup" "${CACHE_DIR}/cargo"

if ! command -v docker >/dev/null 2>&1; then
    echo "Error: docker is required but not installed." >&2
    exit 1
fi

if [[ ! -f "${ASTERINAS_DIR}/Makefile" ]]; then
    echo "Error: Asterinas source not found at ${ASTERINAS_DIR}." >&2
    echo "Run: git submodule update --init vendor/asterinas" >&2
    exit 1
fi

if [[ ! -d "${ASTERINAS_DIR}/.git" ]]; then
    echo "Error: vendor/asterinas exists but is not a git checkout." >&2
    exit 1
fi

echo "Building Asterinas kernel using ${IMAGE_TAG}..."
echo "Build log: ${LOG_FILE}"

# WARNING: The Asterinas dev container runs as root. Building inside it may
# create root-owned files under vendor/asterinas/target/ and
# vendor/asterinas/build/. Ownership is restored to the current user below.
TTY_FLAG=""
if [[ -t 0 ]]; then TTY_FLAG="-t"; fi

DOCKER_DEV_FLAGS=("--privileged" "--network=host")
if [[ -c /dev/kvm ]]; then
    DOCKER_DEV_FLAGS+=("-v" "/dev/kvm:/dev/kvm")
fi

docker run --rm -i ${TTY_FLAG} "${DOCKER_DEV_FLAGS[@]}" \
    -v "${CACHE_DIR}/rustup:/root/.rustup" \
    -v "${CACHE_DIR}/cargo:/root/.cargo" \
    -v "${ASTERINAS_DIR}:/root/asterinas" \
    "${IMAGE_TAG}" \
    bash -c "rustup toolchain install ${RUST_TOOLCHAIN} --component rust-src,rustc-dev,llvm-tools-preview --target x86_64-unknown-none,riscv64imac-unknown-none-elf,loongarch64-unknown-none-softfloat,aarch64-unknown-none-softfloat && export RUSTUP_TOOLCHAIN=${RUST_TOOLCHAIN} && cd /root/asterinas && make kernel" 2>&1 | tee "${LOG_FILE}"

# Restore ownership of build artifacts created by the root-run container.
if [[ -d "${ASTERINAS_DIR}/target" ]]; then
    if command -v sudo >/dev/null 2>&1; then
        sudo chown -R "$(id -u):$(id -g)" "${ASTERINAS_DIR}/target" || true
    else
        chown -R "$(id -u):$(id -g)" "${ASTERINAS_DIR}/target" || true
    fi
fi

if [[ -d "${ASTERINAS_DIR}/build" ]]; then
    if command -v sudo >/dev/null 2>&1; then
        sudo chown -R "$(id -u):$(id -g)" "${ASTERINAS_DIR}/build" || true
    else
        chown -R "$(id -u):$(id -g)" "${ASTERINAS_DIR}/build" || true
    fi
fi

# Copy the primary kernel artifact out if it exists.
KERNEL_ELF="${ASTERINAS_DIR}/target/osdk/asterinas-osdk-bin.elf"
if [[ -f "${KERNEL_ELF}" ]]; then
    cp "${KERNEL_ELF}" "${OUTPUT_DIR}/asterinas-kernel.elf"
    echo "Output: ${OUTPUT_DIR}/asterinas-kernel.elf"
fi

echo "Asterinas kernel build complete."
