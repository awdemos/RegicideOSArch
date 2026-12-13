#!/bin/bash
# Install RegicideOSArch to disk from the live session.
#
# Calamares is not in the Arch repos for this snapshot, so the installer is
# archinstall (the official guided installer) wrapped in a login autostart
# entry that opens it in the session terminal. The wrapper only launches on
# live media (squashfs/overlay root) so it does not pop up on an installed
# system.
set -euo pipefail

[[ "${REGICIDE_DESKTOP:-cosmic}" == "cosmic" ]] || exit 0

# Wrapper that opens the installer, guarded to live media only.
cat > /usr/local/bin/regicide-installer << 'EOF'
#!/bin/bash
# Open the guided RegicideOS installer. Live media only.
set -euo pipefail
root_fstype="$(findmnt -no FSTYPE / 2>/dev/null || true)"
case "$root_fstype" in
    squashfs|overlay|ramfs)
        ;;
    *)
        # Installed system: nothing to do.
        exit 0
        ;;
esac

# cosmic-term cannot exec arbitrary commands (its CLI is --help/--version/-w
# only; passing -e segfaults it in libwayland-client). Use xterm, which is
# reliable under XWayland, and -hold so a crash leaves the error readable.
# archinstall hard-requires root; regicide is wheel NOPASSWD on live media.
command -v xterm >/dev/null 2>&1 || exit 0
exec xterm -title "RegicideOS Installer" -fa Monospace -fs 12 -geometry 132x40 \
    -hold -e sudo archinstall
EOF
chmod 0755 /usr/local/bin/regicide-installer

# Login autostart entry honored by the cosmic session.
install -Dm 0644 /dev/stdin /etc/xdg/autostart/regicide-installer.desktop << 'EOF'
[Desktop Entry]
Type=Application
Name=Install RegicideOS
Comment=Guided installer for RegicideOSArch
Exec=/usr/local/bin/regicide-installer
Terminal=false
EOF