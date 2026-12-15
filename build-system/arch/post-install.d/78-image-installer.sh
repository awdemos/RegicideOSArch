#!/usr/bin/env bash
# 78-image-installer.sh — guided RegicideOSArch disk installer (image replay).
#
# Writes /usr/local/bin/regicide-install: a guided installer that puts the
# FULL RegicideOSArch image on disk (btrfs ROOTS/OVERLAY/HOME layout,
# identical to build-qemu-image.sh), instead of a stock archinstall.
# Sources: live/rootfs.img from the ISO (no network needed).
set -euo pipefail

[[ "${REGICIDE_DESKTOP:-cosmic}" == "cosmic" ]] || exit 0

cat > /usr/local/bin/regicide-install << 'INSTALLER_EOF'
#!/usr/bin/env bash
# RegicideOSArch guided disk installer — replays the full live image onto a
# target disk. Layout mirrors build-system/arch/build-qemu-image.sh:
#   p1 EFI    512M  vfat   (ESP)
#   p2 ROOTS  12G   btrfs  /            (rootfs extracted from the ISO)
#   p3 OVERLAY 4G   btrfs  /overlay     (etc/var/usr upper+work subvolumes)
#   p4 HOME   rest  btrfs  /home        (subvol "home", seeded from rootfs)
# UEFI only. Live media only.
set -uo pipefail

log()  { printf '\n==> %s\n' "$*"; }
die()  { printf '\nERROR: %s\n' "$*" >&2; exit 1; }

# --- environment guards ---------------------------------------------------
[[ ${EUID} -eq 0 ]] || die "run me with sudo:  sudo /usr/local/bin/regicide-install"
root_fstype="$(findmnt -no FSTYPE / 2>/dev/null || true)"
case "$root_fstype" in
    squashfs|overlay|ramfs) ;;
    *) die "this installer only runs from live media (root fstype: $root_fstype)" ;;
esac
[[ -d /sys/firmware/efi ]] || die "UEFI firmware required (no /sys/firmware/efi)"

# --- locate the live rootfs image on the ISO -------------------------------
SQUASHFS=""
while read -r mnt _; do
    if [[ -f "${mnt}/live/rootfs.img" ]]; then SQUASHFS="${mnt}/live/rootfs.img"; break; fi
done < <(findmnt -rnno TARGET,FSTYPE | awk '$2=="iso9660"{print $1}')
if [[ -z "$SQUASHFS" ]]; then
    SQUASHFS="$(find /run /mnt /var/lib /media -maxdepth 5 -name rootfs.img -type f 2>/dev/null | head -n1 || true)"
fi
[[ -n "$SQUASHFS" && -f "$SQUASHFS" ]] || die "cannot find live/rootfs.img on the ISO"

# --- non-interactive mode (testing/automation) ------------------------------
# REGICIDE_INSTALL_AUTO="disk=sda;rootpw=***;userpw=***;hostname=regicideos;confirm=YES"
AUTO="${REGICIDE_INSTALL_AUTO:-}"
auto_get() { local k="$1"; [[ ";$AUTO;" == *";$k="* ]] && printf '%s' "${AUTO#*$k=}" | sed 's/;.*$//' || true; }
A_DISK="$(auto_get disk)"; A_ROOTPW="$(auto_get rootpw)"; A_USERPW="$(auto_get userpw)"
A_HOST="$(auto_get hostname)"; A_CONFIRM="$(auto_get confirm)"

# --- disk selection ----------------------------------------------------------
list_disks() {
    # No -p: NAME must stay bare ("sda") — every other path in this script
    # assumes bare names (and prepends /dev/ itself). No MODEL column: model
    # strings contain spaces ("QEMU VIRTIO Disk") and shift the TYPE field,
    # which silently emptied the whole list.
    lsblk -dno NAME,SIZE,TYPE | awk '$3=="disk"{printf "  %s  %s\n", "/dev/"$1, $2}'
}
# The live medium (ISO device the rootfs came from), bare name w/o partition.
iso_device() {
    local d
    d="$(findmnt -rnno SOURCE,FSTYPE | awk '$2=="iso9660"{print $1; exit}' || true)"
    d="${d#/dev/}"; d="${d%p*}"
    printf '%s' "$d"
}
# Candidate target disks: real disks, non-removable, not the live medium,
# largest first (bytes). USB install sticks and card readers are RM=1 and
# drop out automatically; on a typical machine exactly one disk survives.
auto_candidates() {
    local iso; iso="$(iso_device)"
    # No -p: bare NAMEs so the iso exclusion ($1!=iso) and the zram/loop/
    # ram/sr/dm- prefix filter actually match. With /dev/-prefixed names the
    # live medium was never excluded and auto_pick returned "/dev/sda",
    # which do_install then doubled to "/dev//dev/sda" (ENOENT everywhere).
    lsblk -bno NAME,SIZE,RM,TYPE 2>/dev/null \
        | awk -v iso="$iso" '$4=="disk" && $3==0 && $1!=iso {print $1, $2}' \
        | grep -vE '^(zram|loop|ram|sr|dm-)' \
        | sort -k2,2nr
}
auto_pick_disk() {
    local c; c="$(auto_candidates)"
    [[ -n "$c" ]] || die "no suitable target disk: need a non-removable disk other than the live media"
    printf '%s\n' "$c" | head -n1 | awk '{print $1}'
}
pick_disk() {
    log "Available disks:"
    list_disks
    local iso; iso="$(iso_device)"
    local sel="" name cand
    while true; do
        printf 'Target disk (e.g. sda; empty = auto-pick): '
        read -r name || true
        if [[ -z "$name" ]]; then
            # Empty line (or EOF on a headless tty): auto-pick when there is
            # exactly one candidate instead of dying with "no disk selected".
            cand="$(auto_candidates)"
            if [[ "$(printf '%s\n' "$cand" | grep -c . || true)" == "1" ]]; then
                name="$(printf '%s\n' "$cand" | head -n1 | awk '{print $1}')"
                log "auto-picking the only target disk: /dev/$name"
            else
                die "no disk selected (type a disk name, or attach a non-removable target disk)"
            fi
        fi
        name="${name#/dev/}"
        [[ -n "$iso" && "$name" == "$iso" ]] && { echo "refusing: that is the live medium"; continue; }
        [[ -b "/dev/$name" ]] || { echo "not a block device: /dev/$name"; continue; }
        lsblk -dn "/dev/$name" >/dev/null 2>&1 || { echo "not a disk: /dev/$name"; continue; }
        sel="$name"; break
    done
    # Result via global, NOT stdout: this function prompts on the terminal,
    # and $(pick_disk) would swallow the prompts/list into the variable —
    # the user would type a disk name at an invisible prompt and then hit
    # "confirmation mismatch" at the visible one.
    PICKED_DISK="$sel"
}

confirm_destructive() {
    local disk="$1"
    log "ABOUT TO ERASE /dev/$disk COMPLETELY (all partitions and data)"
    printf 'Type the disk name (%s) to proceed: ' "$disk"
    read -r ans
    [[ "$ans" == "$disk" ]] || die "confirmation mismatch — nothing was written"
}

# --- the install -------------------------------------------------------------
EFI_MIB=512; ROOTS_MIB=12288; OVERLAY_MIB=4096

do_install() {
    local disk="$1" rootpw="$2" userpw="$3" hostname="$4"
    local DEV="/dev/$disk"
    # Fail fast on a bad target instead of barreling through every step
    # against a nonexistent device (this script deliberately runs without
    # -e; each step must guard itself).
    [[ -b "$DEV" ]] || die "target is not a block device: $DEV"
    local EFI_P="${DEV}1" ROOTS_P="${DEV}2" OVERLAY_P="${DEV}3" HOME_P="${DEV}4"

    # Never operate on a mounted partition.
    local mp; mp="$(findmnt -rnno SOURCE | grep -c "^${DEV}" || true)"
    [[ "$mp" -eq 0 ]] || die "/dev/$disk has mounted partitions — unmount first"

    log "Partitioning $DEV (GPT: EFI 512M / ROOTS 12G / OVERLAY 4G / HOME rest)"
    wipefs -a "$DEV" >/dev/null || true
    sgdisk --clear "$DEV" >/dev/null
    sgdisk --new=1:0:+${EFI_MIB}M    --typecode=1:ef00 --change-name=1:EFI     "$DEV" >/dev/null
    sgdisk --new=2:0:+${ROOTS_MIB}M  --typecode=2:8300 --change-name=2:ROOTS   "$DEV" >/dev/null
    sgdisk --new=3:0:+${OVERLAY_MIB}M --typecode=3:8300 --change-name=3:OVERLAY "$DEV" >/dev/null
    sgdisk --new=4:0:0               --typecode=4:8300 --change-name=4:HOME    "$DEV" >/dev/null
    partprobe "$DEV" 2>/dev/null || true
    sleep 2

    log "Formatting"
    mkfs.vfat -F 32 -n EFI "$EFI_P" >/dev/null
    mkfs.btrfs -f -L OVERLAY "$OVERLAY_P" >/dev/null
    mkfs.btrfs -f -L HOME "$HOME_P" >/dev/null
    mkfs.btrfs -f -L ROOTS "$ROOTS_P" >/dev/null

    local W; W="$(mktemp -d /tmp/regicide-install-XXXXXX)"
    mkdir -p "$W"/{overlay,home,roots,efi}
    mount "$OVERLAY_P" "$W/overlay"
    btrfs subvolume create "$W/overlay/etc"  >/dev/null
    btrfs subvolume create "$W/overlay/var"  >/dev/null
    btrfs subvolume create "$W/overlay/usr"  >/dev/null
    btrfs subvolume create "$W/overlay/home" >/dev/null
    mkdir -p "$W/overlay"/{etc,var,usr}/{upper,work}
    umount "$W/overlay"

    mount "$HOME_P" "$W/home"
    btrfs subvolume create "$W/home/home" >/dev/null
    umount "$W/home"

    log "Extracting RegicideOSArch rootfs from $SQUASHFS (several minutes)"
    mount "$ROOTS_P" "$W/roots"
    unsquashfs -no-xattrs -f -d "$W/roots" "$SQUASHFS" >/dev/null
    chown -R root:root "$W/roots/etc" "$W/roots/var" "$W/roots/usr/lib/systemd" 2>/dev/null || true

    mkdir -p "$W/roots/overlay" "$W/roots/boot/efi"
    mkdir -p "$W/roots/var/lib/systemd" "$W/roots/var/lib/lastlog"

    log "Seeding /home subvolume"
    mount "$HOME_P" "$W/home"
    cp -a "$W/roots/home/." "$W/home/home/" 2>/dev/null || true
    chown -R 1000:1000 "$W/home/home/regicide" 2>/dev/null || true
    umount "$W/home"

    log "fstab + overlay mount units"
    cat > "$W/roots/etc/fstab" << 'FSTAB'
# RegicideOSArch installed system
LABEL=ROOTS   /       btrfs   defaults,noatime           0 0
LABEL=OVERLAY /overlay btrfs   defaults,noatime           0 0
LABEL=HOME    /home   btrfs   subvol=home,defaults,noatime 0 0
FSTAB
    mkdir -p "$W/roots/etc/systemd/system/local-fs.target.wants"
    for dir in etc var usr; do
        cat > "$W/roots/etc/systemd/system/${dir}.mount" << MOUNT
[Unit]
Description=Overlay mount for /${dir}
Requires=overlay.mount
After=overlay.mount local-fs-pre.target
Before=local-fs.target
DefaultDependencies=no

[Mount]
What=overlay
Where=/${dir}
Type=overlay
# Overlayfs workdirs must live inside the matching subvolume (renames
# across btrfs subvolumes fail with EXDEV).
Options=lowerdir=/${dir},upperdir=/overlay/${dir}/upper,workdir=/overlay/${dir}/work

[Install]
WantedBy=local-fs.target
MOUNT
        ln -sf "../${dir}.mount" "$W/roots/etc/systemd/system/local-fs.target.wants/${dir}.mount"
    done

    log "Kernel + initramfs"
    if [[ ! -f "$W/roots/boot/vmlinuz-linux" ]]; then
        local k; k="$(find "$W/roots/boot" -maxdepth 1 -name 'vmlinuz-*' -type f | head -n1 || true)"
        [[ -n "$k" ]] && cp "$k" "$W/roots/boot/vmlinuz-linux" || die "no kernel in rootfs /boot"
    fi
    if [[ ! -f "$W/roots/boot/initramfs-linux.img" ]]; then
        local i; i="$(find "$W/roots/boot" -maxdepth 1 \( -name 'initramfs-*' -o -name 'initrd-*' \) -type f | head -n1 || true)"
        [[ -n "$i" ]] && cp "$i" "$W/roots/boot/initramfs-linux.img" || die "no initramfs in rootfs /boot"
    fi

    log "GRUB configuration"
    mount "$EFI_P" "$W/efi"
    mkdir -p "$W/efi/grub" "$W/efi/EFI/BOOT" "$W/efi/EFI/fedora"
    cat > "$W/efi/grub/grub.cfg" << 'GRUBCFG'
set default="RegicideOSArch"
set timeout=5
set color_normal=light-gray/black
set color_highlight=green/black
search --no-floppy --label --set=roots ROOTS

menuentry "RegicideOSArch" {
    linux ($roots)/boot/vmlinuz-linux root=LABEL=ROOTS quiet splash rw console=ttyS0,115200n8
    initrd ($roots)/boot/initramfs-linux.img
}

menuentry "RegicideOSArch (Recovery)" {
    linux ($roots)/boot/vmlinuz-linux root=LABEL=ROOTS quiet splash rw single console=ttyS0,115200n8
    initrd ($roots)/boot/initramfs-linux.img
}

menuentry "RegicideOSArch (Verbose)" {
    linux ($roots)/boot/vmlinuz-linux root=LABEL=ROOTS verbose rw console=ttyS0,115200n8
    initrd ($roots)/boot/initramfs-linux.img
}
GRUBCFG
    cp "$W/efi/grub/grub.cfg" "$W/efi/EFI/fedora/grub.cfg"
    cp "$W/efi/grub/grub.cfg" "$W/efi/EFI/BOOT/grub.cfg"

    log "Installing GRUB + regenerating initramfs (chroot)"
    mkdir -p "$W/roots"/{dev,proc,sys,run,tmp,boot/efi}
    mount "$EFI_P" "$W/roots/boot/efi"
    mount --bind /dev "$W/roots/dev"
    mount --bind /proc "$W/roots/proc"
    mount --bind /sys "$W/roots/sys"
    mount --bind /run "$W/roots/run"
    mount -t tmpfs -o mode=1777,nodev,nosuid,size=2G tmpfs "$W/roots/tmp"

    env -u TMPDIR chroot "$W/roots" /bin/bash -c '
        set -e
        export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
        mkdir -p /etc/default
        cat > /etc/default/grub << GRUBDEFAULT
GRUB_DEFAULT=0
GRUB_TIMEOUT=5
GRUB_DISTRIBUTOR="RegicideOSArch"
GRUB_CMDLINE_LINUX_DEFAULT="quiet splash"
GRUB_CMDLINE_LINUX=""
GRUB_PRELOAD_MODULES="part_gpt"
GRUBDEFAULT
        mkinitcpio -P
        grub-install --modules="part_gpt btrfs" --force \
            --target=x86_64-efi --efi-directory=/boot/efi \
            --boot-directory=/boot/efi --removable --recheck --no-nvram
    ' || die "chroot GRUB/initramfs step failed"

    log "System identity"
    [[ -n "$hostname" ]] && echo "$hostname" > "$W/roots/etc/hostname"
    # Fresh machine-id: systemd regenerates on first boot.
    : > "$W/roots/etc/machine-id"
    # passwd --stdin takes ONLY the password on stdin (not user:pass), and
    # chpasswd lives in /usr/sbin on Arch. Errors are left visible.
    set_pw() {
        local u="$1" p="$2"
        if [[ -n "$p" ]]; then
            printf '%s\n' "$p" | chroot "$W/roots" /usr/bin/passwd --stdin "$u" \
                || echo "WARN: could not set password for $u"
        else
            chroot "$W/roots" /usr/bin/passwd -l "$u" >/dev/null 2>&1 \
                || echo "WARN: could not lock $u"
        fi
    }
    set_pw root "$rootpw"
    set_pw regicide "$userpw"

    log "Unmounting"
    # The installer lives on live media only: strip every installer artifact
    # from the target so the installed system carries none of it.
    log "Removing installer from target (live-media only)"
    rm -f "$W/roots/usr/local/bin/regicide-install" \
          "$W/roots/usr/local/bin/regicide-installer" \
          "$W/roots/usr/local/bin/regicide-autoinstall" \
          "$W/roots/etc/regicide-install.conf" \
          "$W/roots/etc/systemd/system/regicide-autoinstall.service" \
          "$W/roots/etc/systemd/system/multi-user.target.wants/regicide-autoinstall.service" \
          "$W/roots/etc/xdg/autostart/regicide-installer.desktop" \
          "$W/roots/usr/share/applications/regicide-installer.desktop"
    rm -f "$W"/roots/usr/share/icons/hicolor/*/apps/regicide-installer.png*
    for m in tmp run sys proc dev boot/efi; do umount -R "$W/roots/$m" 2>/dev/null || umount "$W/roots/$m" 2>/dev/null || true; done
    umount "$W/efi" "$W/roots" 2>/dev/null || true
    sync
    rmdir "$W" 2>/dev/null || rm -rf "$W" 2>/dev/null || true

    log "DONE — RegicideOSArch is installed on /dev/$disk"
    echo "    Reboot, remove the install media when prompted, and log in."
}

ask_pw() {
    # $1 = prompt label; returns via stdout; empty allowed (account locked)
    local label="$1" pw1 pw2
    printf '%s (empty = lock account): ' "$label"
    stty -echo 2>/dev/null || true
    read -r pw1
    printf '%s (repeat): ' "$label"
    read -r pw2
    stty echo 2>/dev/null || true
    if [[ "$pw1" != "$pw2" ]]; then
        echo "passwords do not match — locking this account"
        printf ''
    else
        printf '%s' "$pw1"
    fi
}

# --- entry point -------------------------------------------------------------
if [[ -n "$AUTO" ]]; then
    MENU_CHOICE=1
else
    echo
    echo "  RegicideOSArch installer"
    echo "    1) Install RegicideOSArch to disk (full image, recommended)"
    echo "    2) archinstall — stock Arch guided install (not RegicideOS)"
    printf 'Choice [1]: '
    read -r MENU_CHOICE
    MENU_CHOICE="${MENU_CHOICE:-1}"
fi

if [[ "$MENU_CHOICE" == "2" ]]; then
    log "Starting archinstall (stock Arch — does NOT install RegicideOSArch)"
    exec archinstall
fi

log "RegicideOSArch installer — full image install (no network needed)"
if [[ -n "$A_DISK" ]]; then
    DISK="$A_DISK"
elif [[ -n "$AUTO" ]]; then
    DISK="$(auto_pick_disk)"
    log "auto mode without disk= — picked /dev/$DISK"
else
    pick_disk
    DISK="$PICKED_DISK"
fi
# Normalize: TARGET_DISK in the conf (or a typed name) may carry the /dev/
# prefix; do_install prepends it itself.
DISK="${DISK#/dev/}"
if [[ -z "$A_CONFIRM" ]]; then
    confirm_destructive "$DISK"
else
    [[ "$A_CONFIRM" == "YES" ]] || die "AUTO mode requires confirm=YES"
fi
if [[ -n "$AUTO" || -n "$A_ROOTPW" || -n "$A_USERPW" ]]; then
    # AUTO mode never prompts: under the service unit stdin is /dev/null, so
    # an ask_pw() there would silently lock both accounts. Empty passwords
    # in AUTO mean "lock the account", per /etc/regicide-install.conf docs.
    ROOTPW="$A_ROOTPW"; USERPW="$A_USERPW"
else
    ROOTPW="$(ask_pw 'root password')"
    USERPW="$(ask_pw 'regicide password')"
fi
HOSTN="${A_HOST:-}"
if [[ -z "$HOSTN" && -z "$AUTO" ]]; then
    printf 'Hostname [regicideos]: '
    read -r HOSTN
    HOSTN="${HOSTN:-regicideos}"
fi
HOSTN="${HOSTN:-regicideos}"

do_install "$DISK" "$ROOTPW" "$USERPW" "$HOSTN"
INSTALLER_EOF
chmod 0755 /usr/local/bin/regicide-install

# Point the live-session autostart at the RegicideOS installer. The .desktop
# entry must launch the xterm WRAPPER (regicide-install reads stdin prompts
# and needs a terminal; COSMIC autostart gives none — Terminal=false means a
# direct Exec would run invisibly and die).
cat > /etc/xdg/autostart/regicide-installer.desktop << 'EOF'
[Desktop Entry]
Type=Application
Name=Install RegicideOS
Comment=Guided installer for RegicideOSArch
Exec=/usr/local/bin/regicide-installer
Terminal=false
StartupNotify=false
EOF
chmod 0644 /etc/xdg/autostart/regicide-installer.desktop

# The session launcher (kept for manual relaunch): full installer by default.
cat > /usr/local/bin/regicide-installer << 'EOF'
#!/bin/bash
# Open the guided RegicideOS installer. Live media only.
set -euo pipefail
root_fstype="$(findmnt -no FSTYPE / 2>/dev/null || true)"
case "$root_fstype" in
    squashfs|overlay|ramfs) ;;
    *) exit 0 ;;
esac
command -v xterm >/dev/null 2>&1 || exit 0
exec xterm -title "RegicideOS Installer" -fa Monospace -fs 12 -geometry 132x40 \
    -hold -e sudo /usr/local/bin/regicide-install
EOF
chmod 0755 /usr/local/bin/regicide-installer

# --- unattended install (live-ISO appliance mode) ----------------------------
# The ISO already contains the finished image and the live session is only
# installation media, so by default the stick installs itself on boot with
# zero prompts: regicide-autoinstall.service runs before the desktop, writes
# the full image to the only sane target disk, powers off when done, and
# strips every installer artifact from the target (see do_install above).
# Override via /etc/regicide-install.conf (overlay-writable in the live
# session) or REGICIDE_INSTALL_AUTO for testing.
cat > /etc/regicide-install.conf << CONF
# RegicideOSArch unattended install settings (live ISO only; stripped from
# the installed system). AUTO_INSTALL=0 to disable boot-time auto-install.
AUTO_INSTALL=1
# Empty = auto-pick: largest non-removable disk that is not the live media.
TARGET_DISK=
ROOT_PASSWORD=***
USER_PASSWORD=***
HOSTNAME=regicideos
CONF
chmod 0644 /etc/regicide-install.conf

cat > /usr/local/bin/regicide-autoinstall << 'AUTOINSTALL_EOF'
#!/usr/bin/env bash
# Boot-time unattended installer (live ISO appliance mode). Runs before the
# desktop as a oneshot service. Never touches an installed system; on failure
# it logs and lets boot continue so the interactive installer is reachable.
set -uo pipefail
root_fstype="$(findmnt -no FSTYPE / 2>/dev/null || true)"
case "$root_fstype" in
    squashfs|overlay|ramfs) ;;
    *) exit 0 ;;
esac
CONF_FILE=/etc/regicide-install.conf
[[ -f "$CONF_FILE" ]] || exit 0
# shellcheck disable=SC1090
. "$CONF_FILE"
[[ "${AUTO_INSTALL:-0}" == "1" ]] || exit 0

LOG=/tmp/regicide-install.log
say() {
    printf '%s\n' "$*" >> "$LOG"
    printf '%s\n' "$*" > /dev/tty1 2>/dev/null || true
    printf '%s\n' "$*" > /dev/console 2>/dev/null || true
}

say "=== RegicideOSArch unattended install starting ==="
say "This takes several minutes. Live progress: $LOG"
AUTO_STR="rootpw=${ROOT_PASSWORD:-};userpw=${USER_PASSWORD:-};hostname=${HOSTNAME:-regicideos};confirm=YES"
[[ -n "${TARGET_DISK:-}" ]] && AUTO_STR="disk=${TARGET_DISK};${AUTO_STR}"

if REGICIDE_INSTALL_AUTO="$AUTO_STR" /usr/local/bin/regicide-install >> "$LOG" 2>&1; then
    say "=== Install complete ==="
    say "Remove the install media, then power on. Powering off now."
    sync
    sleep 5
    systemctl poweroff 2>/dev/null || poweroff -f
else
    rc=$?
    say "=== Install FAILED (exit $rc) — last lines of $LOG follow ==="
    # Show WHY on the console: the detailed output only goes to $LOG, and a
    # bare "FAILED" after "install starting" reads as a hung install.
    tail -n 12 "$LOG" > /dev/tty1 2>/dev/null || true
    tail -n 12 "$LOG" > /dev/console 2>/dev/null || true
    say "Continuing to the desktop; run 'sudo /usr/local/bin/regicide-install' interactively."
    exit 0
fi
AUTOINSTALL_EOF
chmod 0755 /usr/local/bin/regicide-autoinstall

mkdir -p /etc/systemd/system
cat > /etc/systemd/system/regicide-autoinstall.service << 'UNIT_EOF'
[Unit]
Description=RegicideOSArch unattended disk install (live ISO only)
After=local-fs.target systemd-udev-settle.service
Wants=systemd-udev-settle.service

[Service]
Type=oneshot
ExecStart=/usr/local/bin/regicide-autoinstall
TimeoutStartSec=0

[Install]
WantedBy=multi-user.target
UNIT_EOF
chmod 0644 /etc/systemd/system/regicide-autoinstall.service
if ! systemctl enable regicide-autoinstall.service 2>/dev/null; then
    mkdir -p /etc/systemd/system/multi-user.target.wants
    ln -sf ../regicide-autoinstall.service \
        /etc/systemd/system/multi-user.target.wants/regicide-autoinstall.service
fi

echo "regicide-install installed"