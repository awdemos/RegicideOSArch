#!/usr/bin/env python3
"""RegicideOSArch ARM64 Build Pipeline - Dagger orchestration for Arch Linux ARM builds.

Produces a bootable ARM64 rootfs, SquashFS live image, and QCOW2 VM image.
"""

import argparse
import asyncio
import os
import subprocess
import sys
from pathlib import Path

import dagger

import dagger_common
import performance


def _processes_holding(path: Path) -> list[tuple[str, str]]:
    """Return (pid, cmdline) pairs of processes holding `path` open (Linux /proc).

    Catches qemu VMs and other long-running processes that keep the path
    open (e.g. as a disk image). Runs best-effort; returns [] on non-Linux.
    """
    try:
        st = path.stat()
    except OSError:
        return []
    target = str(path)
    holders: list[tuple[str, str]] = []
    # Kernel-level locks: scan /proc/locks for this file's inode.
    try:
        ino = st.st_ino
        for line in open("/proc/locks", "r"):
            parts = line.split()
            if len(parts) >= 6:
                try:
                    dev_ino = parts[5].split(":")[-1]
                except IndexError:
                    continue
                if dev_ino == str(ino):
                    holders.append((parts[4], "kernel lock in /proc/locks"))
                    break
    except OSError:
        pass
    # Open-fd scan.
    try:
        for pid in os.listdir("/proc"):
            if not pid.isdigit():
                continue
            fd_dir = f"/proc/{pid}/fd"
            try:
                fds = os.listdir(fd_dir)
            except OSError:
                continue
            for fd in fds:
                try:
                    link = os.readlink(f"{fd_dir}/{fd}")
                except OSError:
                    continue
                if os.path.realpath(link) == target or link == target:
                    try:
                        cmd = open(f"/proc/{pid}/cmdline", "rb").read().replace(b"\0", b" ").decode(errors="replace")[:200]
                    except OSError:
                        cmd = "?"
                    holders.append((pid, cmd))
                    break
    except OSError:
        pass

    seen = set()
    out = []
    for pid, cmd in holders:
        if pid not in seen:
            seen.add(pid)
            out.append((pid, cmd))
    return out


def _assert_output_not_in_use(path: Path, what: str) -> None:
    """Abort the build if `path` is currently held open by a process.

    This exists so a freshly-built image can never be written over a running
    VM's disk (or other in-use path). The guard errs on the side of refusing.
    """
    if not path.exists():
        return
    holders = _processes_holding(path)
    if holders:
        listing = "; ".join(f"pid {p}: {c}" for p, c in holders)
        raise SystemExit(
            f"ERROR: refusing to overwrite {what} at {path}\n"
            f"       {what} is currently in use by: {listing}\n"
            f"       Close or stop that process, or choose a different output path."
        )


def _cpu_count() -> int:
    """Return the number of host CPUs to expose to the build container."""
    return os.cpu_count() or 4


def _load_package_list(name: str) -> list[str]:
    """Read a newline-separated package list, skipping blanks and comments."""
    path = Path(__file__).parent / "packages" / f"{name}.txt"
    with path.open("r", encoding="utf-8") as f:
        return [line.strip() for line in f if line.strip() and not line.startswith("#")]


async def build_arch_cosmic_arm64(
    client: dagger.Client,
    defer_flatpaks: bool = True,
    profile: performance.PerformanceProfile | None = None,
) -> dagger.Container:
    """Build RegicideOSArch COSMIC rootfs in an Arch Linux ARM container."""

    if profile is None:
        profile = performance.PerformanceProfile.from_environment(False)
    src = client.host().directory(
        ".",
        exclude=[
            ".git/",
            "build-system/arch/output/",
            "target/",
            "*.img",
            "*.tar.xz",
            "*.tar",
            "*.qcow2",
            "*.vdi",
            "*.raw",
            "*.log",
            ".serena/",
            ".env",
            ".env.*",
        ],
    )

    jobs = _cpu_count()

    # Pinned Arch Linux ARM base image. The menci/archlinuxarm image is a
    # public AArch64 rootfs with working pacman/keyring configuration.
    base = (
        client.container()
        .from_("menci/archlinuxarm@sha256:4ce4f12cae8461f6293b7a3bd66da75f65c0a2786337aef847413cb707c3de48")
        .with_env_variable("MAKEFLAGS", f"-j{jobs}")
    )

    # Arch Linux ARM's pacman uses sandboxing that fails inside Dagger's
    # container environment. Disable it before any sync/install operations.
    with_keyring = (
        base.with_exec([
            "bash", "-c",
            "sed -i '/^\\[options\\]/a DisableSandbox' /etc/pacman.conf; "
            "sed -i 's/^DownloadUser/#DownloadUser/' /etc/pacman.conf; "
            "pacman-key --init; "
            "pacman-key --populate archlinux; "
            "pacman -Sy --noconfirm archlinux-keyring || true",
        ])
        .with_exec([
            "bash", "-c",
            "pacman -S --noconfirm reflector || true; "
            "reflector --latest 20 --protocol https --sort rate --save /etc/pacman.d/mirrorlist || true; "
            "sed -i 's/^#DisableDownloadTimeout/DisableDownloadTimeout/' /etc/pacman.conf || true; "
            "grep -q '^DisableDownloadTimeout' /etc/pacman.conf || echo 'DisableDownloadTimeout' >> /etc/pacman.conf; "
            "cat >> /etc/pacman.conf <<'EOF'\n"
            "NoExtract = usr/share/doc/*\n"
            "NoExtract = usr/share/man/*\n"
            "NoExtract = usr/share/info/*\n"
            "NoExtract = usr/share/help/*\n"
            "NoExtract = usr/share/gtk-doc/html/*\n"
            "EOF",
        ])
    )

    flatpaks_flag = "1" if defer_flatpaks else "0"

    # Seed the ARM64 pacman cache, install the VM packages, and save the
    # cache.  Save again after post-install so additional packages are cached.
    vm_packages = _load_package_list("vm-arm64")
    with_keyring = dagger_common.seed_pacman_cache(
        with_keyring, client, cache_name="regicide-arch-arm64-pacman"
    )
    with_rootfs = with_keyring.with_exec(
        ["pacman", "-S", "--needed", "--noconfirm", "--disable-download-timeout"] + vm_packages
    )
    with_rootfs = dagger_common.save_pacman_cache(
        with_rootfs, client, cache_name="regicide-arch-arm64-pacman"
    )

    stages = dagger_common.post_install_stage_names()
    with_post = dagger_common.run_post_install_stages(
        with_rootfs,
        client,
        src,
        stages,
        {
            "REGICIDE_ENABLE_NVIDIA": "1",
            "REGICIDE_DEFER_FLATPAKS": flatpaks_flag,
            # Same knob as the amd64 pipeline: arm64 runs the identical
            # post-install.d stages (incl. 58-btrfs-assistant), so a missing
            # forward here would silently re-enable the AUR source build.
            "REGICIDE_BINARY_ONLY": os.environ.get("REGICIDE_BINARY_ONLY", "0"),
        },
    )
    with_post = dagger_common.save_pacman_cache(
        with_post, client, cache_name="regicide-arch-arm64-pacman"
    )

    return dagger_common.create_rootfs_tarball(
        with_post,
        "regicide-arch.tar.xz",
        compression="xz",
        profile=profile,
        exclude_pacman_cache=False,
        exclude_gzip_tarball=False,
    )


async def build_iso(
    client: dagger.Client,
    tarball: dagger.File,
    profile: performance.PerformanceProfile | None = None,
) -> dagger.File:
    """Create a SquashFS image from a stage4 tarball for live ISO use."""

    if profile is None:
        profile = performance.PerformanceProfile.from_environment(False)
    builder = (
        client.container()
        .from_("alpine:latest@sha256:28bd5fe8b56d1bd048e5babf5b10710ebe0bae67db86916198a6eec434943f8b")
    )

    # Seed/save the apk cache so the package install is content-cacheable.
    builder = dagger_common.seed_apk_cache(builder, client)
    builder = builder.with_exec(["apk", "add", "squashfs-tools", "tar", "xz"])
    builder = dagger_common.save_apk_cache(builder, client)

    builder = (
        builder
        .with_file("/tmp/regicide-arch.tar.xz", tarball)
        .with_exec(["mkdir", "-p", "/tmp/rootfs"])
        .with_exec([
            "tar", "-C", "/tmp/rootfs", "-xpJf", "/tmp/regicide-arch.tar.xz",
        ])
        .with_exec([
            "mksquashfs", "/tmp/rootfs", "/tmp/regicide-arch.img",
            *performance.squashfs_arguments(
                profile,
                default_level=19,
                default_processors=None,
            ),
        ])
    )

    return builder.file("/tmp/regicide-arch.img")


async def build_qcow2_locally(
    tarball_path: Path,
    output_path: Path,
    disk_size: str,
) -> None:
    """Build a bootable ARM64 QCOW2 image from a stage4 tarball on the host."""

    script = Path(__file__).parent / "arch" / "build-qemu-image-arm64.sh"
    if not script.exists():
        raise FileNotFoundError(f"Image builder script not found: {script}")

    print(f"Building ARM64 QCOW2 image: {output_path}")
    subprocess.run(
        [str(script), str(tarball_path), str(output_path), disk_size],
        check=True,
    )
    print(f"QCOW2 image complete: {output_path}")


async def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build RegicideOSArch ARM64 COSMIC rootfs, SquashFS, and optional QCOW2."
    )
    parser.add_argument(
        "--plain",
        action="store_true",
        help="Use plain Dagger progress output (useful for logs and CI)",
    )
    parser.add_argument(
        "--qcow2",
        action="store_true",
        help="Also build an unencrypted ARM64 QCOW2 disk image",
    )
    parser.add_argument(
        "--qcow2-size",
        default="20G",
        help="Disk size for the optional QCOW2 image (default: 20G)",
    )
    parser.add_argument(
        "--qcow2-output",
        default="build-system/arch/output/regicide-arch-arm64.qcow2",
        help="Output path for the optional QCOW2 image",
    )
    parser.add_argument(
        "--no-defer-flatpaks",
        dest="defer_flatpaks",
        action="store_false",
        default=True,
        help="Install all Flatpak apps during the image build instead of on first boot",
    )
    performance.add_performance_arguments(parser)
    args = parser.parse_args()
    profile = performance.PerformanceProfile.from_environment(args.extreme)

    if args.plain:
        os.environ["DAGGER_PROGRESS"] = "plain"

    config = dagger.Config(log_output=sys.stdout)
    async with dagger.Connection(config) as client:
        out_dir = Path("build-system/arch/output")
        metrics = performance.BuildMetrics(
            profile,
            out_dir / performance.METRICS_FILENAMES["arm64"],
        )

        # Guard: refuse to overwrite any output that a process is holding
        # open (e.g. a live qemu VM whose qcow2 lives at this path).
        tarball_target = out_dir / "regicide-arch-arm64.tar.xz"
        squashfs_target = out_dir / "regicide-arch-arm64.img"
        _assert_output_not_in_use(tarball_target, "tarball output")
        _assert_output_not_in_use(squashfs_target, "squashfs output")
        if args.qcow2:
            _assert_output_not_in_use(Path(args.qcow2_output).resolve(), "qcow2 output")

        with metrics.stage("rootfs"):
            print("Building RegicideOSArch ARM64 COSMIC rootfs...")
            build_container = await build_arch_cosmic_arm64(
                client,
                defer_flatpaks=args.defer_flatpaks,
                profile=profile,
            )
            tarball = build_container.file("/var/tmp/regicide-arch.tar.xz")

            print("Exporting stage4 tarball...")
            await tarball.export(str(out_dir / "regicide-arch-arm64.tar.xz"))
            print("Output: build-system/arch/output/regicide-arch-arm64.tar.xz")
            tarball_path = out_dir / "regicide-arch-arm64.tar.xz"

        with metrics.stage("squashfs"):
            print("Creating SquashFS image...")
            iso_image = await build_iso(client, tarball, profile=profile)
            squashfs_path = out_dir / "regicide-arch-arm64.img"
            await iso_image.export(str(squashfs_path))
            print(f"Output: {squashfs_path}")

        if args.qcow2:
            qcow2_output = Path(args.qcow2_output).resolve()
            with metrics.stage("qcow2"):
                await build_qcow2_locally(
                    tarball_path=tarball_path,
                    output_path=qcow2_output,
                    disk_size=args.qcow2_size,
                )

        metrics.record_artifact("rootfs_tarball", tarball_path)
        metrics.record_artifact("squashfs", squashfs_path)
        if args.qcow2:
            metrics.record_artifact("qcow2", qcow2_output)
        metrics.write()
        print(f"Build metrics: {out_dir / performance.METRICS_FILENAMES['arm64']}")


if __name__ == "__main__":
    asyncio.run(main())
