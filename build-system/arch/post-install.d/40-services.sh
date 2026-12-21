#!/bin/bash
# Enable system services for the selected init system.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=../init-common.sh
source "${SCRIPT_DIR}/../init-common.sh"

if [[ "${REGICIDE_INIT}" == "openrc" ]]; then
    # OpenRC enables services by runlevel symlink. The bare Arch base ships
    # only a handful of init scripts, so each enable is conditional: a missing
    # script is expected before the desktop packages land and must not fail the
    # build.
    mkdir -p /etc/runlevels/boot /etc/runlevels/default /etc/runlevels/sysinit

    oc_enable() {
        local svc="$1" rl="$2"
        if [[ -f "/etc/init.d/${svc}" ]]; then
            ln -sf "/etc/init.d/${svc}" "/etc/runlevels/${rl}/${svc}"
        else
            echo "note: ${svc} init script absent; skipping (runlevel ${rl})"
        fi
    }

    oc_enable sshd default
    oc_enable NetworkManager default
    # Time sync: chrony replaces the systemd time daemon under OpenRC.
    oc_enable chronyd default

    if [[ "${REGICIDE_DESKTOP:-cosmic}" == "cosmic" ]]; then
        oc_enable cosmic-greeter default
    fi
    if [[ "${REGICIDE_DESKTOP:-cosmic}" == "xfce" ]]; then
        oc_enable lightdm default
    fi

    # VM-only services are enabled only when the VM extras are present.
    if [[ "${REGICIDE_ENABLE_VM_EXTRAS:-1}" == "1" ]]; then
        oc_enable qemu-guest-agent default
        oc_enable spice-vdagentd default
    fi

    # PipeWire and the desktop audio stack start per-session under the desktop,
    # so there is no system-wide unit to enable here.

    # First-boot rollback must run before the overlay is mounted.
    oc_enable regicide-rollback-apply boot
else
    systemctl enable NetworkManager || true
    systemctl enable cups || true
    systemctl enable systemd-timesyncd || true
    if [[ "${REGICIDE_DESKTOP:-cosmic}" == "cosmic" ]]; then
        systemctl enable cosmic-greeter || true
    fi
    if [[ "${REGICIDE_DESKTOP:-cosmic}" == "xfce" ]]; then
        systemctl enable lightdm || true
    fi
    # VM-only services are enabled only when the VM extras are present.
    if [[ "${REGICIDE_ENABLE_VM_EXTRAS:-1}" == "1" ]]; then
        systemctl enable qemu-guest-agent || true
        systemctl enable spice-vdagentd || true
    fi
    systemctl enable sshd || true

    # The packaged sshdgenkeys.service is required by sshd.service and creates
    # host-specific keys on first boot instead of baking them into the image.

    systemctl --global enable pipewire.socket pipewire-pulse.socket wireplumber.service || true

    systemctl enable regicide-rollback-apply.service || true
fi