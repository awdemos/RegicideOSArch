#!/bin/bash
# Shared helpers for the Asterinas build/run/test harness.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
ASTERINAS_DIR="${PROJECT_ROOT}/vendor/asterinas"
OUTPUT_DIR="${SCRIPT_DIR}/output"
CACHE_DIR="${SCRIPT_DIR}/.cache"
IMAGE_TAG="asterinas/dev:0.19.0-20261012"
PATCH_FILE="${SCRIPT_DIR}/unwinding-pin.patch"

check_docker() {
    if ! command -v docker >/dev/null 2>&1; then
        echo "Error: docker is required but not installed." >&2
        exit 1
    fi
}

check_asterinas() {
    if [[ ! -f "${ASTERINAS_DIR}/Makefile" ]]; then
        echo "Error: Asterinas source not found at ${ASTERINAS_DIR}." >&2
        echo "Run: git submodule update --init vendor/asterinas" >&2
        exit 1
    fi

    if [[ ! -e "${ASTERINAS_DIR}/.git" ]]; then
        echo "Error: vendor/asterinas exists but is not a git checkout." >&2
        exit 1
    fi
}

ensure_dirs() {
    mkdir -p "${OUTPUT_DIR}"
    mkdir -p "${CACHE_DIR}/rustup" "${CACHE_DIR}/cargo/registry" "${CACHE_DIR}/cargo/git"
}

# The privileged container runs as root and may leave root-owned files in the
# Asterinas build tree and the local cache. Restore ownership on exit so local
# work can keep going.
fix_ownership() {
    local owner
    owner="$(id -u):$(id -g)"
    local -a paths=("${CACHE_DIR}")
    if [[ -d "${ASTERINAS_DIR}/target" ]]; then
        paths+=("${ASTERINAS_DIR}/target")
    fi
    if [[ -d "${ASTERINAS_DIR}/build" ]]; then
        paths+=("${ASTERINAS_DIR}/build")
    fi

    if command -v sudo >/dev/null 2>&1; then
        sudo chown -R "${owner}" "${paths[@]}" 2>/dev/null || true
    else
        chown -R "${owner}" "${paths[@]}" 2>/dev/null || true
    fi
}

cleanup() {
    revert_compat_patch
    fix_ownership
}

# Apply the unwinding compatibility patch only if it has not already been
# applied. This keeps the operation idempotent and avoids "already applied"
# warnings.
apply_compat_patch() {
    if [[ ! -f "${PATCH_FILE}" ]]; then
        return 0
    fi

    if patch -d "${ASTERINAS_DIR}" -p1 --dry-run --forward --reject-file=- <"${PATCH_FILE}" >/dev/null 2>&1; then
        patch -d "${ASTERINAS_DIR}" -p1 --forward --reject-file=- <"${PATCH_FILE}" >/dev/null
    fi
}

# Revert the compatibility patch by restoring Cargo.toml (and Cargo.lock, which
# cargo may update during the build) from git. Safe to call even when the patch
# is not present.
revert_compat_patch() {
    if [[ -e "${ASTERINAS_DIR}/.git" ]]; then
        git -C "${ASTERINAS_DIR}" checkout -- Cargo.toml Cargo.lock >/dev/null 2>&1 || true
    fi
}

# Return Docker device/volume flags suitable for the Asterinas dev container.
docker_dev_flags() {
    local -a flags=("--privileged" "--network=host")
    if [[ -c /dev/kvm ]]; then
        flags+=("-v" "/dev/kvm:/dev/kvm")
    fi
    printf '%s\n' "${flags[@]}"
}

# Run a command inside the Asterinas dev container. The command is executed in
# the patched Asterinas source tree; the patch is reverted on the host after
# the container exits.
run_in_container() {
    local command="$1"
    local -a tty_args=()
    if [[ -t 0 ]]; then
        tty_args=("-t")
    fi

    local -a dev_flags
    mapfile -t dev_flags < <(docker_dev_flags)

    apply_compat_patch

    docker run --rm -i "${tty_args[@]}" "${dev_flags[@]}" \
        -e "OSDK_LOCAL_DEV=1" \
        -v "${CACHE_DIR}/rustup:/root/.rustup" \
        -v "${CACHE_DIR}/cargo/registry:/root/.cargo/registry" \
        -v "${CACHE_DIR}/cargo/git:/root/.cargo/git" \
        -v "${ASTERINAS_DIR}:/root/asterinas" \
        "${IMAGE_TAG}" \
        bash -c "cd /root/asterinas && ${command}"

    revert_compat_patch
}

# Timestamp string suitable for log file names.
now() {
    date +%Y%m%d-%H%M%S
}
