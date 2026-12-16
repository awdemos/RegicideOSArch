#!/usr/bin/env bash
# 79-wallpapers.sh — RegicideOSArch brand wallpapers (black/red) + installer
# app entry so the live-media installer is discoverable via app-grid search.
#
# The default COSMIC wallpaper asset is REPLACED in place (same filename), so
# cosmic-session/cosmic-settings resolve the brand art everywhere with zero
# config. Both designs also stay available in the wallpaper picker.
set -euo pipefail

[[ "${REGICIDE_DESKTOP:-cosmic}" == "cosmic" ]] || exit 0

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="${SRC_DIR:-$(cd "${SCRIPT_DIR}/../../.." && pwd)}"
WP="${REPO_ROOT}/build-system/arch/wallpapers"

[[ -f "${WP}/regicideos-crown-dark-3840x2160.png" ]] || { echo "WARN: wallpaper assets missing"; exit 0; }
[[ -f "${WP}/regicideos-spiral-3840x2160.png" ]] || { echo "WARN: NIN-inspired assets missing"; exit 0; }

# Default background (dark) — replaced in place, filename kept for resolvers.
# NIN-inspired geometric set (2026-12-16): the spiral is the default.
install -Dm644 "${WP}/regicideos-spiral-3840x2160.png" \
    /usr/share/backgrounds/cosmic/system76-cosmic-dark.png

# Picker options (also shown in cosmic-settings wallpaper list): the three
# NIN-inspired designs first, then the legacy brand art.
for wp in spiral grid rings; do
    install -Dm644 "${WP}/regicideos-${wp}-3840x2160.png" \
        "/usr/share/backgrounds/cosmic/regicideos-${wp}.png"
done
install -Dm644 "${WP}/regicideos-crown-dark-3840x2160.png" \
    /usr/share/backgrounds/cosmic/regicideos-crown.png
install -Dm644 "${WP}/regicideos-seal-3840x2160.png" \
    /usr/share/backgrounds/cosmic/regicideos-seal.png

# Installer icon + searchable application entry (live media only — the
# installer strips these from installed targets itself).
install -Dm644 "${WP}/regicide-crown-icon-256.png" \
    /usr/share/icons/hicolor/256x256/apps/regicide-installer.png

cat > /usr/share/applications/regicide-installer.desktop << 'EOF'
[Desktop Entry]
Type=Application
Name=Install RegicideOSArch
GenericName=Installer
Comment=Replay the full RegicideOSArch image onto a disk
Exec=/usr/local/bin/regicide-installer
Icon=regicide-installer
Categories=System;
Terminal=false
StartupNotify=false
EOF
chmod 0644 /usr/share/applications/regicide-installer.desktop

echo "RegicideOS wallpapers + installer app entry installed"