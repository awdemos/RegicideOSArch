#!/bin/bash
# Configure mkinitcpio for Btrfs + LUKS boot.
#
# The initramfs hook that starts PID 1 follows the init axis: systemd builds get
# the `systemd` hook, OpenRC builds get `openrc`. Shipping the wrong hook means
# the initramfs never reaches the real init and the kernel panics with
# "Attempted to kill init".
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=../init-common.sh
source "${SCRIPT_DIR}/../init-common.sh"

mkdir -p /etc/mkinitcpio.conf.d
rm -f /etc/mkinitcpio.conf.d/99-regicide-luks.conf
cat > /etc/mkinitcpio.conf.d/99-regicide.conf << EOF
MODULES=(btrfs)
HOOKS=(base ${REGICIDE_INIT_HOOK} autodetect microcode modconf kms keyboard sd-vconsole block sd-encrypt filesystems fsck)
COMPRESSION="zstd"
EOF
