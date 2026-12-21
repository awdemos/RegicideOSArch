"""Regression tests for OpenRC as a first-class init variant in RegicideOSArch.

Arch ships systemd through the `base` meta-package, so the OpenRC variant is an
explicit swap rather than a rename: an extra package, a different mkinitcpio
hook, runlevel symlinks instead of `systemctl enable`, and runtime checks that
never call systemctl. These tests lock that plumbing so a refactor cannot
silently collapse OpenRC back into "systemd with a different binary".

They parse the build sources and exercise the shell snippets in a subshell;
they start no Dagger engine, no QEMU, and need no root.
"""

import os
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARCH = ROOT / "build-system" / "arch"
INIT_COMMON = ARCH / "init-common.sh"
POST_INSTALL = ARCH / "post-install.sh"
INITRAMFS = ARCH / "post-install.d" / "00-initramfs.sh"
SERVICES = ARCH / "post-install.d" / "40-services.sh"
FIRSTBOOT = ARCH / "post-install.d" / "65-firstboot.sh"
STAGE8 = ARCH / "stage8-vm-test.sh"
DAGGER_COMMON = ROOT / "build-system" / "dagger_common.py"
PIPELINE = ROOT / "build-system" / "dagger_pipeline.py"
INIT_PKGS = ROOT / "build-system" / "packages" / "init-openrc.txt"

INIT_VARIANTS = ("systemd", "openrc")


def _read(path: Path) -> str:
    return path.read_text()


def _source_init_common(init: str) -> dict:
    """Run init-common.sh with REGICIDE_INIT set and return the resolved vars."""
    script = (
        'source "$1"; '
        'echo "INIT=${REGICIDE_INIT}"; '
        'echo "HOOK=${REGICIDE_INIT_HOOK}"; '
        'echo "PKGS=${REGICIDE_INIT_PACKAGES}"; '
        'echo "REMOVE=${REGICIDE_INIT_REMOVE}"'
    )
    result = subprocess.run(
        ["bash", "-c", script, "bash", str(INIT_COMMON)],
        capture_output=True,
        text=True,
        env={**os.environ, "REGICIDE_INIT": init},
    )
    assert result.returncode == 0, result.stderr
    return dict(
        line.split("=", 1) for line in result.stdout.strip().splitlines() if "=" in line
    )


@pytest.mark.parametrize("init", INIT_VARIANTS)
def test_init_common_resolves_variant(init):
    fields = _source_init_common(init)
    assert fields["INIT"] == init
    assert fields["HOOK"] == init
    assert fields["REMOVE"] == "systemd"
    if init == "systemd":
        # base already provides systemd; nothing extra to install.
        assert fields["PKGS"] == ""
    else:
        assert "openrc" in fields["PKGS"]


def test_init_common_rejects_unknown_init():
    # Sourced from a script (not bash -c) so the nonzero status is observable:
    # init-common.sh uses `return` when sourced, which propagates to the caller.
    result = subprocess.run(
        ["bash", "-c", 'source "$1" && echo ok', "_", str(INIT_COMMON)],
        capture_output=True,
        text=True,
        env={**os.environ, "REGICIDE_INIT": "runit"},
    )
    assert result.returncode != 0, "init-common.sh accepted an unsupported init system"
    assert "ok" not in result.stdout
    assert "unsupported REGICIDE_INIT" in result.stderr


def test_initramfs_hook_follows_init_axis():
    """The wrong mkinitcpio hook panics the kernel with 'Attempted to kill init'."""
    src = _read(INITRAMFS)
    assert "init-common.sh" in src, "00-initramfs.sh does not resolve the init axis"
    # The hook must be interpolated, not hardcoded.
    assert "${REGICIDE_INIT_HOOK}" in src
    assert "HOOKS=(base systemd" not in src, "mkinitcpio hook is hardcoded to systemd"
    # The heredoc must be unquoted or the interpolation never happens.
    assert re.search(r"cat > .*99-regicide\.conf << EOF", src), (
        "the mkinitcpio heredoc is quoted; ${REGICIDE_INIT_HOOK} would not expand"
    )


def test_services_branches_on_init():
    src = _read(SERVICES)
    assert "init-common.sh" in src
    assert '${REGICIDE_INIT}" == "openrc"' in src
    branch = src.split('${REGICIDE_INIT}" == "openrc"', 1)[1].split("\nelse\n", 1)[0]
    # OpenRC enables by runlevel symlink, conditionally: the bare Arch base does
    # not ship every init script and a missing one must not fail the build.
    assert "oc_enable" in branch
    assert "/etc/runlevels/" in branch
    assert "systemctl" not in branch
    # systemd-timesyncd has no OpenRC equivalent; chronyd does.
    assert "chronyd" in branch
    assert "systemd-timesyncd" not in branch


def test_firstboot_branches_on_init():
    src = _read(FIRSTBOOT)
    assert "init-common.sh" in src
    branch = src.split('${REGICIDE_INIT}" == "openrc"', 1)[1].split("\nelse\n", 1)[0]
    # machine-id must still be set before sshd starts, or clones share identity.
    assert "machine-id" in branch
    assert "systemd-machine-id-setup" not in branch
    assert "systemctl mask" not in branch


def test_post_install_exports_init_to_all_stages():
    src = _read(POST_INSTALL)
    assert "init-common.sh" in src, "post-install.sh does not resolve the init axis"
    # Every numbered stage script must see the same value.
    assert "export" in _read(INIT_COMMON)


def test_openrc_package_list_exists_and_is_clean():
    src = _read(INIT_PKGS)
    lines = [l.strip() for l in src.splitlines() if l.strip() and not l.startswith("#")]
    assert "openrc" in lines
    # Never list systemd here; the swap removes it separately.
    assert "systemd" not in lines


def test_dagger_common_exposes_init_helpers():
    src = _read(DAGGER_COMMON)
    assert "def init_packages" in src
    assert "def remove_packages" in src
    # pacman refuses to drop a required package; a refusal must fail the build
    # rather than ship two init systems.
    assert "refusing to ship two init systems" in src


def test_pipeline_threads_init():
    src = _read(PIPELINE)
    m = re.search(r'add_argument\(\s*"--init",\s*choices=\["systemd", "openrc"\]', src)
    assert m, "--init flag missing or missing its choices"
    assert 'init: str = "systemd"' in src
    assert 'if init not in ("systemd", "openrc"):' in src
    assert '"REGICIDE_INIT": init' in src
    assert "init=args.init" in src
    assert "dagger_common.init_packages(init)" in src
    assert "dagger_common.remove_packages" in src


def test_openrc_variant_fails_loudly_not_silently():
    """Arch ships no openrc package, so the variant must refuse to build.

    Verified 2026-12-21 in a clean archlinux:base container: pacman -Sl has no
    openrc (nor runit/s6/dinit/sysvinit), and AUR openrc 0.64.1 fails against
    meson 1.13. Requesting the variant must raise with that reason instead of
    reaching pacman deep in a stage or shipping an image with no init.
    """
    src = _read(PIPELINE)
    assert "NotImplementedError" in src, "openrc variant does not refuse to build"
    assert "no openrc package" in src
    # The guard must come before any package work.
    guard = src.index("not buildable on Arch yet")
    install = src.index("dagger_common.install_packages")
    assert guard < install, "openrc guard is after the package install"


def test_openrc_package_list_documents_the_gap():
    """The package list must not imply openrc is installable today."""
    src = _read(INIT_PKGS)
    assert "NOT INSTALLABLE" in src.upper()
    assert "aur" in src.lower()
    assert "meson" in src


def test_stage8_parameterizes_runtime_checks():
    src = _read(STAGE8)
    for var in (
        "INIT_MOUNT_CHECKS",
        "INIT_SERVICE_QUERY",
        "INIT_FAILED_QUERY",
        "INIT_KEYGEN_QUERY",
        "INIT_GREETER_QUERY",
        "INIT_DIAG_BOOT",
        "INIT_DIAG_SERVICES",
    ):
        assert var in src, f"stage8 does not parameterize {var}"
    # The checks array and the diagnostic bundle must not hardwire systemctl.
    checks_block = src.split("checks=(", 1)[1].split("\n)\n", 1)[0]
    assert "systemctl" not in checks_block, (
        "stage8 checks array still hardwires systemctl; OpenRC images would fail"
    )
    assert "journalctl" not in checks_block
    diag = src.split("Collect full diagnostic bundle", 1)[1]
    assert "journalctl" not in diag and "systemctl status" not in diag


def test_stage8_openrc_branch_uses_rc_tools():
    src = _read(STAGE8)
    openrc_branch = src.split('${REGICIDE_INIT}" == "openrc"', 1)[1].split("else", 1)[0]
    assert "rc-service" in openrc_branch
    assert "rc-status" in openrc_branch
    assert "systemctl" not in openrc_branch
    # OpenRC has no .mount units, so the mount checks assert the mounts instead.
    assert "findmnt" in openrc_branch


def test_stage8_expands_correctly_for_each_init():
    """The parameterization must actually expand, not merely be present."""
    script = ROOT / "tests" / "fixtures" / "check-stage8-init-expansion.sh"
    assert script.exists(), "missing the stage8 expansion fixture"
    result = subprocess.run(["bash", str(script)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    out = result.stdout
    assert "=== REGICIDE_INIT=systemd ===" in out and "=== REGICIDE_INIT=openrc ===" in out
    systemd_part = out.split("=== REGICIDE_INIT=openrc")[0]
    openrc_part = out.split("=== REGICIDE_INIT=openrc")[1]
    assert "systemctl is-active sshd:active" in systemd_part
    assert "rc-service sshd:started" in openrc_part
    assert "systemctl" not in openrc_part