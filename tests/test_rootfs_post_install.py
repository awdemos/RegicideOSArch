import importlib.util
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
ARCH = ROOT / "build-system" / "arch"
POST_INSTALL = ARCH / "post-install.d"


def test_sudo_dropin_matches_stage8_verifier():
    source = (POST_INSTALL / "10-users-sudo.sh").read_text()
    assert "/etc/sudoers.d/10-regicide-wheel" in source
    assert "/etc/sudoers.d/99-wheel" not in source


def test_default_user_password_is_regicide():
    # Getty/PAM reject empty passwords, so the image must ship a usable one
    # (README documents regicide/regicide); root stays locked.
    source = (POST_INSTALL / "10-users-sudo.sh").read_text()
    assert 'REGICIDE_USER_PASSWORD:-regicide' in source
    assert 'passwd -6' in source
    assert 'passwd -d regicide' not in source
    assert 'passwd -l root' in source


def test_sourcing_stages_get_init_common_staged():
    # The Dagger container never sees the repo tree; a stage that sources
    # ../init-common.sh must have it staged as a sibling (build 2026-12-21
    # failed: 00-initramfs.sh could not find /tmp/stages/../init-common.sh).
    _spec = importlib.util.spec_from_file_location(
        "dagger_common", ROOT / "build-system" / "dagger_common.py"
    )
    assert _spec is not None and _spec.loader is not None
    _mod = importlib.util.module_from_spec(_spec)
    sys.modules.setdefault("dagger_common", _mod)
    _spec.loader.exec_module(_mod)
    _INIT_COMMON_SOURCERS = _mod._INIT_COMMON_SOURCERS
    _stage_repo_inputs = _mod._stage_repo_inputs

    stage_dir = ROOT / "build-system" / "arch" / "post-install.d"
    for stage in sorted(_INIT_COMMON_SOURCERS):
        source = (stage_dir / stage).read_text()
        assert "init-common.sh" in source, f"{stage} sources init-common"
        assert "/tmp/init-common.sh" not in source
        assert _stage_repo_inputs(stage) == []
    # every stage that sources it must be listed
    for f in sorted(stage_dir.glob("*.sh")):
        if "init-common.sh" in f.read_text():
            assert f.name in _INIT_COMMON_SOURCERS, f"{f.name} sources init-common but is not staged"


def test_build_does_not_generate_ssh_host_keys():
    source = (POST_INSTALL / "40-services.sh").read_text()
    assert "ssh-keygen -A" not in source


def test_stage7_requires_packaged_first_boot_ssh_key_generation():
    source = (ARCH / "stage7-verify.sh").read_text()
    assert "/usr/lib/systemd/system/sshdgenkeys.service" in source
    assert "Wants=sshdgenkeys.service" in source


def test_stage8_checks_packaged_ssh_key_generation_unit():
    source = (ARCH / "stage8-vm-test.sh").read_text()
    assert "systemctl is-active --quiet sshdgenkeys.service && ls" in source
    assert "sshd-keygen@ed25519.service" not in source


def test_cleanup_does_not_recursively_reset_home_ownership():
    source = (POST_INSTALL / "80-cleanup.sh").read_text()
    reset_loop = source.split("for uid in 1000 1001;", 1)[1]
    assert "for path in /etc /boot /overlay /roots /usr /var;" in reset_loop
    assert 'chown --from="${uid}:${uid}" root:root / || true' in reset_loop
    assert 'chown --from="${uid}:${uid}" root:root / -R' not in reset_loop
    assert "chown -R regicide:regicide /home/regicide" in source


def test_cleanup_preserves_recovery_home_ownership():
    source = (POST_INSTALL / "80-cleanup.sh").read_text()
    assert "chown -R 1001:1001 /.recovery/home/recovery" in source


def test_cleanup_restores_user_editable_network_and_mount_configuration():
    source = (POST_INSTALL / "80-cleanup.sh").read_text()
    assert 'chown regicide:regicide "${f}"' in source
    assert 'chmod 0664 "${f}"' in source
    assert "if [[ -w" in source


def test_stage7_tar_owner_lookup_normalizes_directory_entries():
    source = (ARCH / "stage7-verify.sh").read_text()
    assert 'sub(/\\/$/, "", path)' in source


def test_stage7_privileged_owner_lookup_uses_extracted_rootfs():
    source = (ARCH / "stage7-verify.sh").read_text()
    assert "stat -c '%U' \"${ROOTS_DIR}/${p#/}\"" in source
    assert "stat -c '%U' \"/${p#/}\"" not in source


def test_overlay_mount_units_are_verified_at_vm_stage():
    stage7 = (ARCH / "stage7-verify.sh").read_text()
    stage8 = (ARCH / "stage8-vm-test.sh").read_text()
    assert "for unit in etc.mount var.mount usr.mount" not in stage7
    for unit in ("etc.mount", "var.mount", "usr.mount"):
        assert f'systemctl is-enabled {unit}' in stage8


def test_regicidedb_stage_is_optional_and_loud():
    source = (POST_INSTALL / "26-regicidedb.sh").read_text()
    assert "REGICIDE_INCLUDE_REGICIDEDB" in source
    assert "REGICIDEDB_BIN_DIR" in source
    assert "regidicedb-server" in source
    assert "regidicedb.service" in source


def test_regicidedb_stage_never_ships_credentials():
    source = (POST_INSTALL / "26-regicidedb.sh").read_text()
    assert "REGICIDEDB_ADMIN_TOKEN=" not in source
    assert "REGICIDEDB_ADMIN_TOKEN=sk" not in source
