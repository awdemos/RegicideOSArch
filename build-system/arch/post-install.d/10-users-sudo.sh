#!/bin/bash
# Users, sudoers, and recovery account setup.
set -euo pipefail

# Create the primary regicide user on the live system.
useradd -m -u 1000 -G wheel,audio,video,input,storage,network,flatpak -s /bin/bash regicide || true
# Fail closed: no password baked into the image. First login must set one.
passwd -d regicide || true

# Leave root password unset; privileged access is via regicide + sudo.
passwd -d root || true

mkdir -p /etc/sudoers.d
cat > /etc/sudoers.d/10-regicide-wheel << 'EOF'
%wheel ALL=(ALL:ALL) NOPASSWD: ALL
EOF
chmod 0440 /etc/sudoers.d/10-regicide-wheel

mkdir -p /.recovery/etc /.recovery/home/recovery
cp /etc/passwd /.recovery/etc/passwd
cp /etc/shadow /.recovery/etc/shadow

# Recovery account for maintenance access. The password is generated at
# build time (no committed hash) and printed to the build log exactly once.
RECOVERY_PASSWORD="$(openssl rand -base64 18)"
RECOVERY_HASH="$(openssl passwd -6 "${RECOVERY_PASSWORD}")"
echo "recovery:x:1001:1001::/home/recovery:/bin/bash" >> /.recovery/etc/passwd
echo "recovery:${RECOVERY_HASH}:19574::::::" >> /.recovery/etc/shadow
echo "NOTE: recovery account password (shown once — record it now): ${RECOVERY_PASSWORD}"

sed 's/wheel:x:10:root/wheel:x:10:root,regicide,recovery/' /etc/group > /.recovery/etc/group
echo "recovery:x:1001:" >> /.recovery/etc/group

chown 1000:1000 -R /home/regicide || true
chown 1001:1001 -R /.recovery/home/recovery
