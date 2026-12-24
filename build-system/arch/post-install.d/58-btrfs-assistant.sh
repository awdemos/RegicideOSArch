#!/bin/bash
# Build and install Btrfs Assistant from the AUR.
# makepkg refuses to run as root, so build as an unprivileged user.
set -euo pipefail

# REGICIDE_BINARY_ONLY=1 keeps the image 100% binary (pacman + Flatpak only):
# this AUR makepkg build is the one source-compile step in the pipeline, so
# skip it and let 90-verify report the missing helper as optional.
if [[ "${REGICIDE_BINARY_ONLY:-0}" == "1" ]]; then
    echo "== btrfs-assistant skipped (REGICIDE_BINARY_ONLY=1: no source builds) =="
    exit 0
fi

# btrfs-assistant is an optional GUI helper built from the AUR. It needs
# fakeroot + a full Qt build toolchain, which are not shipped in the image
# (and absent in containerized builds). Skip cleanly when prerequisites
# are missing so the rest of the image still builds.
if ! command -v fakeroot >/dev/null 2>&1 || [[ ! -d /usr/lib/qt6 ]]; then
    echo "== btrfs-assistant skipped (fakeroot/Qt build toolchain not available) =="
    exit 0
fi

pacman -S --needed --noconfirm git

BUILD_USER=btrfsbuild
useradd -m "${BUILD_USER}"
echo "${BUILD_USER} ALL=(ALL) NOPASSWD: ALL" > "/etc/sudoers.d/99-${BUILD_USER}"
chmod 0440 "/etc/sudoers.d/99-${BUILD_USER}"

su - "${BUILD_USER}" -c '
    set -euo pipefail
    git clone --depth 1 https://aur.archlinux.org/btrfs-assistant.git /tmp/btrfs-assistant
    cd /tmp/btrfs-assistant
    # Suppress Qt 6.11 deprecation warnings treated as errors by upstream build flags.
    export CXXFLAGS="${CXXFLAGS:-} -Wno-error=deprecated-declarations"
    sed -i "s|cmake |cmake -DCMAKE_CXX_FLAGS=\\\"${CXXFLAGS}\\\" |g" PKGBUILD
    makepkg -sri --noconfirm
'

userdel -r "${BUILD_USER}" 2>/dev/null || true
rm -f "/etc/sudoers.d/99-${BUILD_USER}"
rm -rf /tmp/btrfs-assistant
