#!/bin/bash
# RegicideOSArch init-system resolution.
#
# Init system is a first-class build axis, matching RegicideOS: systemd and
# OpenRC produce different package sets, different initramfs hooks, different
# service-enabling mechanisms, and different runtime checks.
#
# Arch ships systemd through the `base` meta-package, so the OpenRC variant is
# an explicit swap: install openrc, remove systemd, and rebuild the initramfs
# with the openrc hook instead of the systemd hook.
#
# Source this from post-install.sh and the build scripts; it only sets
# variables and never mutates the system.

# shellcheck disable=SC2034
REGICIDE_INIT="${REGICIDE_INIT:-systemd}"
case "${REGICIDE_INIT}" in
    systemd)
        # base pulls systemd in; nothing to add or remove.
        REGICIDE_INIT_PACKAGES=""
        REGICIDE_INIT_REMOVE="systemd"
        REGICIDE_INIT_HOOK="systemd"
        ;;
    openrc)
        REGICIDE_INIT_PACKAGES="openrc"
        REGICIDE_INIT_REMOVE="systemd"
        REGICIDE_INIT_HOOK="openrc"
        ;;
    *)
        echo "ERROR: unsupported REGICIDE_INIT: ${REGICIDE_INIT} (expected systemd or openrc)" >&2
        return 1 2>/dev/null || exit 1
        ;;
esac
export REGICIDE_INIT REGICIDE_INIT_PACKAGES REGICIDE_INIT_REMOVE REGICIDE_INIT_HOOK