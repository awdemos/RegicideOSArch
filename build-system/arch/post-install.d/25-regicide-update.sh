#!/bin/bash
# Install the regicide-update suite into the rootfs.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="${SRC_DIR:-$(cd "${SCRIPT_DIR}/../../.." && pwd)}"

pacman -S --needed --noconfirm --disable-download-timeout python-pip || true

# NOTE: do not pre-create bin/ — pip --target skips installing console
# scripts into a directory that already exists.
install -d /usr/lib/regicide-update

# Copy source tree and install the package into /usr/lib/regicide-update.
install -d /tmp/regicide_update_src
cp -r "${REPO_ROOT}/src" /tmp/regicide_update_src/
cp "${REPO_ROOT}/pyproject.toml" /tmp/regicide_update_src/

# pip in the pinned Arch ARM base image is broken (pip._internal.operations.install.wheel
# missing), so fall back to a plain copy + generated console scripts.
if ! (
    cd /tmp/regicide_update_src
    python3 -m pip install . --target /usr/lib/regicide-update --no-deps --quiet
); then
    echo "pip install failed; using manual install for regicide-update"
    rm -rf /usr/lib/regicide-update
    install -d /usr/lib/regicide-update /usr/lib/regicide-update/bin
    cp -r /tmp/regicide_update_src/src/regicide_update /usr/lib/regicide-update/
    install -m644 /tmp/regicide_update_src/pyproject.toml /usr/lib/regicide-update/
    for spec in "regicide-update:regicide_update.cli_update" \
                "regicide-rollback:regicide_update.cli_rollback" \
                "regicide-image:regicide_update.cli_image" \
                "regicide-boot-revert:regicide_update.boot_revert"; do
        cmd="${spec%%:*}"; module="${spec#*:}"
        cat > "/usr/lib/regicide-update/bin/${cmd}" <<EOF
#!/usr/bin/env python3
import sys
sys.path.insert(0, "/usr/lib/regicide-update")
from ${module} import main
if __name__ == "__main__":
    main()
EOF
        chmod 0755 "/usr/lib/regicide-update/bin/${cmd}"
    done
fi

# The console scripts run as the unprivileged default user — the tree
# must be world-readable/executable (review R157: a root-only
# regicide_update package dir broke every CLI with ModuleNotFoundError
# for the regicide user).
chmod -R a+rX /usr/lib/regicide-update

for cmd in regicide-update regicide-rollback regicide-image regicide-boot-revert; do
    if [[ ! -e "/usr/bin/${cmd}" ]]; then
        ln -sf "/usr/lib/regicide-update/bin/${cmd}" "/usr/bin/${cmd}"
    fi
done

PY_VERSION="$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
PY_SITE="/usr/lib/python${PY_VERSION}/site-packages"
if [[ ! -e "${PY_SITE}/regicide_update" ]]; then
    install -d "${PY_SITE}" 2>/dev/null || true
    ln -sf /usr/lib/regicide-update/regicide_update "${PY_SITE}/regicide_update" 2>/dev/null || true
fi

# Install the boot-time revert service.
install -Dm644 "${REPO_ROOT}/data/regicide-rollback-apply.service" \
    /etc/systemd/system/regicide-rollback-apply.service

# Seed overlay helper used by regicide-image after a tarball install.
install -Dm755 "${REPO_ROOT}/build-system/arch/seed-overlays.sh" \
    /usr/lib/regicide-update/seed-overlays.sh || true
