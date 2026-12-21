#!/bin/bash
# Prevent first-boot init from prompting interactively.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=../init-common.sh
source "${SCRIPT_DIR}/../init-common.sh"

if [[ "${REGICIDE_INIT}" == "openrc" ]]; then
    # OpenRC has no firstboot prompt to suppress, but the machine-id must still
    # be set before sshd starts or every clone shares one host key identity.
    [[ -x /usr/bin/machine-id ]] && /usr/bin/machine-id --new 2>/dev/null || true
    # Arch's openrc package still ships systemd-tmpfiles for /usr/lib/tmpfiles.d
    # compatibility; without systemd to run it, drop the runlevel links so
    # rc-status does not report a missing service on a healthy system.
    find /etc/runlevels -name 'systemd-tmpfiles-setup*' -xtype l -delete 2>/dev/null || true
else
    systemd-machine-id-setup || true
    systemctl mask systemd-firstboot.service || true
fi
