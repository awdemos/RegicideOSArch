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
# Non-default desktops suffix their metadata so concurrent builds don't
# clobber each other's SBOM/provenance (matches the artifact sfx).
SFX="${REGICIDE_SFX:-}"
SBOM_OUT="${OUTPUT_DIR}/sbom.cyclonedx${SFX}.json"
PROV_OUT="${OUTPUT_DIR}/provenance${SFX}.json"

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
    --name "regicide-arch${SFX}" \
    --version "$(python3 -c "import tomllib; print(tomllib.load(open('${REPO_ROOT}/pyproject.toml','rb'))['project']['version'])")" \
    --output "${SBOM_OUT}"

python3 "${REPO_ROOT}/supply-chain/provenance.py" \
    --image "${IMAGE}" \
    --arch "${REGICIDE_ARCH:-amd64}" \
    --output "${PROV_OUT}"

# Digest verification runs ONLY against an external pin (env or .sha256
# sidecar authored by a release process). Self-attesting against a freshly
# computed hash of the same artifact proves nothing.
EXPECTED_SHA256="${REGICIDE_EXPECTED_SHA256:-}"
SHA256_ARG=()
if [[ -z "${EXPECTED_SHA256}" && -f "${IMAGE}.sha256" ]]; then
    EXPECTED_SHA256="$(cut -d' ' -f1 "${IMAGE}.sha256")"
fi
if [[ -n "${EXPECTED_SHA256}" ]]; then
    SHA256_ARG=(--sha256 "${EXPECTED_SHA256}")
    echo "Digest pin present: external (sidecar or env) — verifying"
else
    SHA256_ARG=(--skip-digest)
    echo "Digest pin absent: SBOM + provenance checks run; artifact digest is self-attested only."
fi

python3 "${REPO_ROOT}/supply-chain/verify_release.py" \
    --image "${IMAGE}" \
    "${SHA256_ARG[@]}" \
    --provenance "${PROV_OUT}" \
    --sbom "${SBOM_OUT}" || {
        echo "Stage 7b (arch): verification failed (fail-closed)" >&2
        exit 1
    }

echo "Stage 7b (arch): supply-chain release bundle generated"
