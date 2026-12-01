#!/bin/bash
# Ensure critical directories are owned by root regardless of previous chroot uid.
set -euo pipefail

# /opt is a symlink to /usr/opt in this layout; remove any stale one and reset ownership.
rm -rf /opt
mkdir -p /usr/opt
ln -sf /usr/opt /

# Ownership resets: ensure root owns these paths regardless of the uid that ran
# the chroot. Iterate over the uids that have historically been observed.
for uid in 1000 1001; do
    chown --from="${uid}:${uid}" root:root / || true
    for path in /etc /boot /overlay /roots /usr /var; do
        chown --from="${uid}:${uid}" root:root "${path}" -R || true
    done
done

chown root:root /home
chown -R regicide:regicide /home/regicide
chown -R 1001:1001 /.recovery/home/recovery

# /etc/hosts and /etc/fstab may be read-only bind mounts inside the exec
# container; skip ownership/chmod when they can't be modified.
for f in /etc/hosts /etc/fstab; do
    if [[ -w "${f}" ]]; then
        chown regicide:regicide "${f}" 2>/dev/null || true
        chmod 0664 "${f}" 2>/dev/null || true
    fi
done
