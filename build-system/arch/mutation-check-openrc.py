#!/usr/bin/env python3
"""Mutation-check the Arch OpenRC variant tests.

Each mutation breaks one piece of the plumbing; the suite must fail. If a
mutation passes, the test is decorative.
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PY = "/var/tmp/rgos-venv/bin/python"
TEST = "tests/test_openrc_variant.py"

TARGETS = {
    "init": ROOT / "build-system/arch/init-common.sh",
    "initramfs": ROOT / "build-system/arch/post-install.d/00-initramfs.sh",
    "services": ROOT / "build-system/arch/post-install.d/40-services.sh",
    "stage8": ROOT / "build-system/arch/stage8-vm-test.sh",
    "pipeline": ROOT / "build-system/dagger_pipeline.py",
}
BACKUP = {k: p.read_text() for k, p in TARGETS.items()}


def run() -> str:
    r = subprocess.run(
        [PY, "-m", "pytest", TEST, "-q", "-p", "no:cacheprovider"],
        capture_output=True, text=True, cwd=ROOT,
    )
    lines = [l for l in r.stdout.strip().splitlines() if l.strip()]
    return lines[-1] if lines else "NO OUTPUT"


def mutate(key: str, old: str, new: str) -> None:
    p = TARGETS[key]
    s = p.read_text()
    assert old in s, f"anchor missing in {key}: {old!r}"
    p.write_text(s.replace(old, new, 1))


def restore() -> None:
    for k, p in TARGETS.items():
        p.write_text(BACKUP[k])


MUTATIONS = [
    ("init", 'REGICIDE_INIT_HOOK="openrc"', 'REGICIDE_INIT_HOOK="systemd"',
     "openrc hook collapsed to systemd"),
    ("initramfs", "${REGICIDE_INIT_HOOK}", "systemd",
     "mkinitcpio hook hardcoded"),
    ("services", "oc_enable chronyd default", "systemctl enable systemd-timesyncd",
     "OpenRC services reverted to systemctl"),
    ("stage8", '"sshd-service:${INIT_SERVICE_QUERY} sshd:${INIT_SERVICE_EXPECT}"',
     '"sshd-service:systemctl is-active sshd:active"',
     "stage8 hardwired systemctl"),
    ("pipeline", 'choices=["systemd", "openrc"],', 'choices=["systemd"],',
     "--init choices narrowed"),
]

print("BASELINE:", run())
failures = 0
for key, old, new, label in MUTATIONS:
    mutate(key, old, new)
    out = run()
    restore()
    caught = "failed" in out
    print(f"{'CAUGHT ' if caught else 'MISSED '} {label}: {out}")
    if not caught:
        failures += 1
print("RESTORED:", run())
sys.exit(1 if failures else 0)