#!/bin/bash
# Install the optional regicide-workforce AI platform (BI + workforce layers)
# into the rootfs. If its source assets are unavailable, skip successfully
# before package or filesystem operations. Complete asset sets are installed
# into a dedicated prefix with console scripts symlinked into /usr/bin.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="${SRC_DIR:-$(cd "${SCRIPT_DIR}/../../.." && pwd)}"

# ai-workforce is an optional layer; it may not ship in this repository.
if [[ ! -d "${REPO_ROOT}/ai-workforce/src" || ! -f "${REPO_ROOT}/ai-workforce/pyproject.toml" ]]; then
    printf '%s\n' "Optional AI workforce assets are unavailable; skipping 56-ai-workforce stage."
    exit 0
fi

pacman -S --needed --noconfirm --disable-download-timeout python-pip || true

# NOTE: do not pre-create bin/ — pip --target skips installing console
# scripts into a directory that already exists.
install -d /usr/lib/regicide-workforce

# Copy source tree and install the package into /usr/lib/regicide-workforce.
install -d /tmp/regicide_workforce_src
cp -r "${REPO_ROOT}/ai-workforce/src" /tmp/regicide_workforce_src/
cp "${REPO_ROOT}/ai-workforce/pyproject.toml" /tmp/regicide_workforce_src/

# pip in the pinned Arch ARM base image is broken (pip._internal.operations.install.wheel
# missing), so fall back to a plain copy + generated console scripts.
if ! (
    cd /tmp/regicide_workforce_src
    python3 -m pip install . --target /usr/lib/regicide-workforce --no-deps --quiet
); then
    echo "ERROR: pip install failed; falling back to plain source copy" >&2
    echo "ERROR: console scripts missing — install ai-workforce manually" >&2
    rm -rf /usr/lib/regicide-workforce
    install -d /usr/lib/regicide-workforce
    cp -r /tmp/regicide_workforce_src/src/regicide_workforce /usr/lib/regicide-workforce/
    install -m644 /tmp/regicide_workforce_src/pyproject.toml /usr/lib/regicide-workforce/
fi

for cmd in regicide-bi regicide-workforce; do
    if [[ ! -e "/usr/bin/${cmd}" ]]; then
        ln -sf "/usr/lib/regicide-workforce/bin/${cmd}" "/usr/bin/${cmd}"
    fi
done

PY_VERSION="$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
PY_SITE="/usr/lib/python${PY_VERSION}/site-packages"
if [[ ! -e "${PY_SITE}/regicide_workforce" ]]; then
    install -d "${PY_SITE}" 2>/dev/null || true
    ln -sf /usr/lib/regicide-workforce/regicide_workforce "${PY_SITE}/regicide_workforce" 2>/dev/null || true
fi

# Example workflows for first-time users.
install -d /usr/share/regicide-workforce/examples
install -m644 "${REPO_ROOT}"/ai-workforce/examples/*.json \
    /usr/share/regicide-workforce/examples/ 2>/dev/null || true
