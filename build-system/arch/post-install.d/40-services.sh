#!/bin/bash
# Enable system services.
set -euo pipefail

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
