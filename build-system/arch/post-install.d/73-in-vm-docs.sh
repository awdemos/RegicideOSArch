#!/bin/bash
# In-VM orientation docs: /etc/motd + README in the regicide home.
# Review R129 (FAIL): a user SSHing in had no way to learn what the
# machine is or what to do.
set -euo pipefail

cat > /etc/motd <<'EOF'
RegicideOSArch -- Arch Linux ARM64 with the COSMIC desktop.
Project docs and build instructions: https://github.com/awdemos/RegicideOSArch
Local orientation: ~/README.txt    System update: regicide-update
EOF

if [[ -d /home/regicide ]]; then
    cat > /home/regicide/README.txt <<'EOF'
Welcome to RegicideOSArch
=========================

Arch Linux ARM64 VM image with the COSMIC desktop, preinstalled
container tooling (podman, distrobox, flatpak), and AI CLI experiments
(opencode -- run its postinstall once if the stub error appears).

- Update the system:        regicide-update
- Root filesystem:          btrfs, read-only base with overlay /usr and /var
- Serial log (host side):   output/logs/regicide-serial-arm64.log
- Project README:           https://github.com/awdemos/RegicideOSArch

This is a development image with a documented default login; do not
expose it to a network you do not trust.
EOF
    chown regicide:regicide /home/regicide/README.txt || true
fi
