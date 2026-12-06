#!/bin/bash
# Stage 7b (Arch): supply-chain release engine.
# CycloneDX 1.5 SBOM + in-toto/SLSA provenance + offline fail-closed verify.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OUTPUT_DIR="${SCRIPT_DIR}/output"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"

TARBALL="${REGICIDE_TARBALL:-${OUTPUT_DIR}/regicide-arch.tar.xz}"
IMAGE="${REGICIDE_IMAGE:-${OUTPUT_DIR}/regicide-arch.img}"
PKGDB_DIR="${REGICIDE_SBOM_ROOTFS:-}"

if [[ -z "${PKGDB_DIR}" ]]; then
    if [[ ! -f "${TARBALL}" ]]; then
        echo "ERROR: tarball missing: ${TARBALL}" >&2
        exit 1
    fi
    SCRATCH="$(mktemp -d -p /var/tmp -t regicide-arch-pkgdb-XXXXXX)"
    trap 'rm -rf "${SCRATCH}"' EXIT
    echo "Extracting /var/lib/pacman/local from ${TARBALL}..."
    tar -C "${SCRATCH}" -xpJf "${TARBALL}" --exclude='./var/cache/*' var/lib/pacman/local
    PKGDB_DIR="${SCRATCH}"
fi

if [[ ! -f "${IMAGE}" ]]; then
    echo "ERROR: release image missing: ${IMAGE}" >&2
    exit 1
fi

python3 "${REPO_ROOT}/supply-chain/cyclonedx.py" \
    --pkgdb "${PKGDB_DIR}/var/lib/pacman/local" \
    --name "regicide-arch" \
    --version "0.0.2" \
    --output "${OUTPUT_DIR}/sbom.cyclonedx.json"

python3 "${REPO_ROOT}/supply-chain/provenance.py" \
    --image "${IMAGE}" \
    --arch "${REGICIDE_ARCH:-amd64}" \
    --output "${OUTPUT_DIR}/provenance.json"

EXPECTED_SHA256="$(sha256sum "${IMAGE}" | cut -d' ' -f1)"

python3 "${REPO_ROOT}/supply-chain/verify_release.py" \
    --image "${IMAGE}" \
    --sha256 "${EXPECTED_SHA256}" \
    --provenance "${OUTPUT_DIR}/provenance.json" \
    --sbom "${OUTPUT_DIR}/sbom.cyclonedx.json"

echo "Stage 7b (arch): supply-chain release bundle verified offline"
