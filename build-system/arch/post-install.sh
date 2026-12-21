#!/bin/bash
# RegicideOSArch post-install orchestrator.
# Runs every numbered script under post-install.d in sorted order, unless
# POST_INSTALL_STAGE is set, in which case only that one stage runs.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
POST_INSTALL_D="${SCRIPT_DIR}/post-install.d"

# Init system is a first-class axis (systemd | openrc). Resolved once here and
# exported so every numbered stage script sees the same value.
# shellcheck source=init-common.sh
source "${SCRIPT_DIR}/init-common.sh"

# Build profiles passed from the Dagger pipeline. They control optional
# domains such as NVIDIA drivers or first-boot app installation.
REGICIDE_ENABLE_NVIDIA="${REGICIDE_ENABLE_NVIDIA:-1}"
REGICIDE_ENABLE_VM_EXTRAS="${REGICIDE_ENABLE_VM_EXTRAS:-1}"
REGICIDE_DEFER_FLATPAKS="${REGICIDE_DEFER_FLATPAKS:-0}"

if [[ ! -d "${POST_INSTALL_D}" ]]; then
    echo "ERROR: ${POST_INSTALL_D} not found"
    exit 1
fi

if [[ -n "${POST_INSTALL_STAGE:-}" ]]; then
    script="${POST_INSTALL_D}/${POST_INSTALL_STAGE}"
    if [[ ! -x "${script}" && ! -f "${script}" ]]; then
        echo "ERROR: unknown stage: ${POST_INSTALL_STAGE}" >&2
        exit 1
    fi
    echo "== Running ${POST_INSTALL_STAGE} =="
    bash "${script}"
    echo "== ${POST_INSTALL_STAGE} complete =="
    exit 0
fi

shopt -s nullglob
for script in "${POST_INSTALL_D}"/*.sh; do
    echo "== Running $(basename "${script}") =="
    bash "${script}"
done
shopt -u nullglob

echo "RegicideOSArch post-install complete."
