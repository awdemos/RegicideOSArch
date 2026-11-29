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
RUST_TOOLCHAIN="nightly-2026-11-15"

mkdir -p "${OUTPUT_DIR}"
mkdir -p "${CACHE_DIR}/rustup" "${CACHE_DIR}/cargo/registry" "${CACHE_DIR}/cargo/git"

if ! command -v docker >/dev/null 2>&1; then
    echo "Error: docker is required but not installed." >&2
    exit 1
fi

if [[ ! -f "${ASTERINAS_DIR}/Makefile" ]]; then
    echo "Error: Asterinas source not found at ${ASTERINAS_DIR}." >&2
    echo "Run: git submodule update --init vendor/asterinas" >&2
    exit 1
fi

if [[ ! -e "${ASTERINAS_DIR}/.git" ]]; then
    echo "Error: vendor/asterinas exists but is not a git checkout." >&2
    exit 1
fi

echo "Building Asterinas kernel using ${IMAGE_TAG}..."
echo "Build log: ${LOG_FILE}"

# WARNING: The Asterinas dev container runs as root. Building inside it may
# create root-owned files under vendor/asterinas/target/,
# vendor/asterinas/build/, and build-system/asterinas/.cache/. Ownership is
# restored to the current user on exit via the trap below.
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

TTY_FLAG=""
if [[ -t 0 ]]; then TTY_FLAG="-t"; fi

DOCKER_DEV_FLAGS=("--privileged" "--network=host")
if [[ -c /dev/kvm ]]; then
    DOCKER_DEV_FLAGS+=("-v" "/dev/kvm:/dev/kvm")
fi

docker run --rm -i ${TTY_FLAG} "${DOCKER_DEV_FLAGS[@]}" \
    -v "${CACHE_DIR}/rustup:/root/.rustup" \
    -v "${CACHE_DIR}/cargo/registry:/root/.cargo/registry" \
    -v "${CACHE_DIR}/cargo/git:/root/.cargo/git" \
    -v "${ASTERINAS_DIR}:/root/asterinas" \
    "${IMAGE_TAG}" \
    bash -c "/root/.cargo/bin/rustup toolchain install ${RUST_TOOLCHAIN} --component rust-src,rustc-dev,llvm-tools-preview --target x86_64-unknown-none,riscv64imac-unknown-none-elf,loongarch64-unknown-none-softfloat,aarch64-unknown-none-softfloat && export RUSTUP_TOOLCHAIN=${RUST_TOOLCHAIN} && cd /root/asterinas && make kernel" 2>&1 | tee "${LOG_FILE}"

# Copy the primary kernel artifact out if it exists.
KERNEL_ELF="${ASTERINAS_DIR}/target/osdk/asterinas-osdk-bin.elf"
if [[ -f "${KERNEL_ELF}" ]]; then
    cp "${KERNEL_ELF}" "${OUTPUT_DIR}/asterinas-kernel.elf"
    echo "Output: ${OUTPUT_DIR}/asterinas-kernel.elf"
fi

echo "Asterinas kernel build complete."
