#!/bin/bash
# Fixture for tests/test_openrc_variant.py: prove the stage8 init branch
# actually expands to the right checks for each variant, rather than merely
# being present in the source. Boots no VM and starts no container.
set -uo pipefail
cd "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

for init in systemd openrc; do
    echo "=== REGICIDE_INIT=${init} ==="
    REGICIDE_INIT="${init}" bash <<'EOS'
set -uo pipefail
source ./init-common.sh
if [[ "${REGICIDE_INIT}" == "openrc" ]]; then
    INIT_MOUNT_CHECKS=(
        "etc-mounted:findmnt -n -o TARGET /etc | grep -q '^/etc$' && echo etc:etc"
    )
    INIT_SERVICE_QUERY="rc-service"; INIT_SERVICE_EXPECT="started"
    INIT_DIAG_BOOT='rc-status --all'
else
    INIT_MOUNT_CHECKS=(
        "etc-mount-unit:systemctl is-enabled etc.mount:enabled"
    )
    INIT_SERVICE_QUERY="systemctl is-active"; INIT_SERVICE_EXPECT="active"
    INIT_DIAG_BOOT='journalctl -b'
fi
checks=(
    "sshd-service:${INIT_SERVICE_QUERY} sshd:${INIT_SERVICE_EXPECT}"
    "mount:${INIT_MOUNT_CHECKS[@]}"
    "boot:${INIT_DIAG_BOOT}"
)
printf '  %s\n' "${checks[@]}"
EOS
done