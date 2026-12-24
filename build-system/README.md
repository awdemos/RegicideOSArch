# RegicideOSArch Build System

## Overview

This directory contains the build infrastructure for RegicideOSArch, an Arch Linux-based variant of RegicideOS with COSMIC Desktop. The build uses Dagger as a reproducible orchestration layer and standard Arch tooling (`pacman`, `mkinitcpio`) inside a container to produce a bootable root filesystem.

## Architecture

```
build-system/
├── arch/
│   ├── build-qemu-image.sh            # LUKS + Btrfs + GRUB QCOW2 image builder (loop devices)
│   ├── build-qemu-image-guestfish.sh  # Pure guestfish/systemd-boot QCOW2 builder (no loop devices)
│   ├── build-qemu-image-guestmount.sh # FUSE/guestmount GRUB QCOW2 builder (no loop devices)
│   ├── post-install.sh                # VM post-install orchestrator
│   ├── post-install.d/                # VM post-install scripts
│   ├── post-install-wsl.sh            # WSL post-install orchestrator
│   ├── post-install-wsl.d/            # WSL post-install scripts
│   └── output/                        # Generated images and QEMU runner scripts
├── dagger_common.py                   # Shared Dagger helpers
├── dagger_pipeline.py                 # VM pipeline (tarball + SquashFS + optional QCOW2)
├── dagger_pipeline_wsl.py             # WSL pipeline (gzip rootfs tarball)
├── dagger_pipeline_ext4.py            # Ext4 pipeline (kwroot-labelled ext4 for unkernel)
└── README.md                          # This file
```

## Quick Start

### Prerequisites

Install Dagger and make sure you have a working Docker/Podman environment:

```bash
curl -fsSL https://dl.dagger.io/dagger/install.sh | bash
```

> **Note:** the Dagger engine image needs to create the `dagger0` bridge, so it
> cannot run under **rootless Podman**. Use a rootful Docker or Podman runtime.
> If your default `docker` endpoint is rootless Podman, start the rootful socket:
>
> ```bash
> sudo systemctl enable --now podman.socket
> DOCKER_HOST=unix:///run/podman/podman.sock sudo -E dagger run python build-system/dagger_pipeline.py --plain
> ```
>
> When running under `sudo`, use the full path to the Dagger CLI (e.g.
> `~/.local/bin/dagger`) because `sudo` resets `PATH`, and invoke the pipeline
> with the Python interpreter that has the `dagger` package installed (e.g.
> `.venv/bin/python` if you use a virtualenv) rather than the bare system
> `python`.

### Build COSMIC Desktop

```bash
cd /path/to/RegicideOSArch
dagger run python build-system/dagger_pipeline.py
```

This produces `regicide-arch.img`, a SquashFS live image in the current directory.
The `.img` is **not** a bootable USB image; it is the ROOTS filesystem payload.
For a bootable live ISO (`build-system/arch/output/regicide-arch.iso`), pass `--iso`.

### Build an Unencrypted QCOW2 Disk Image

```bash
dagger run python build-system/dagger_pipeline.py --qcow2
```

This exports `build-system/arch/output/regicide-arch.tar.xz` and runs the guestfish
builder to produce `build-system/arch/output/regicide-arch.qcow2`. The generated
`build-system/arch/output/run-qemu.sh` script boots the result.

### Build an Encrypted QCOW2 Disk Image

```bash
dagger run python build-system/dagger_pipeline.py --encrypt
```

You will be prompted twice for a LUKS passphrase. The pipeline exports the tarball to
`build-system/arch/output/regicide-arch.tar.xz` and runs the loop-device GRUB builder
(`build-qemu-image.sh`) to produce `build-system/arch/output/regicide-arch.qcow2`.

### Build Only the QCOW2 from an Existing Tarball

If you already have a `regicide-arch.tar.xz`:

```bash
sudo ./build-system/arch/build-qemu-image.sh --encrypt --passphrase-file /run/luks-passphrase \
  build-system/arch/output/regicide-arch.tar.xz build-system/arch/output/regicide-arch.qcow2 30G
```

### Build a WSL Rootfs Tarball

```bash
dagger run python build-system/dagger_pipeline_wsl.py --plain
```

This produces `build-system/arch/output/regicide-arch-wsl.tar.gz`, a gzip-compressed rootfs suitable for `wsl --import --version 2`.

### Build an Ext4 Image (unkernel)

```bash
DAGGER_PROGRESS=plain dagger run python build-system/dagger_pipeline_ext4.py --plain --extreme
```

(Use `--extreme`: without it the tar stage is single-threaded xz (level 6) and can exceed a 10-minute window on this host; `--extreme` switches to parallel xz level-1.)

This builds the same ARM64 rootfs as the SquashFS/QCOW2 pipeline, then creates a
`kwroot`-labelled ext4 image from it (nominal size `--ext4-size`, default
`20G`) intended to boot under unkernel (`unkernel --distro`, ext2/ext3/ext4/erofs
only). Outputs: `build-system/arch/output/regicide-arch-arm64.ext4` and
`regicide-build-metrics-arm64-ext4.json`. By default the image is built read-only
inside the unkernel container; it must not be overwritten while a process (e.g. a
live VM or an unkernel session using it) has it open — the pipeline refuses.

Useful options: `--ext4-size 16G`, `--ext4-output <path>`, `--no-defer-flatpaks`,
`--extreme`, `--plain`.

After building, verify with `bash build-system/tests/ext4-smoke-test.sh` (static
checks: image exists, ext4 format, kwroot label, metrics file) and
`bash build-system/tests/ext4-smoke-test.sh --boot` for a full unkernel boot check
(needs Node 26 + the unkernel CLI; takes ~2–3 minutes).

For a bootable image, also note the wasm kernel's limitations: the ext4 image
boots as the rootfs but the guest runs an aarch64 userland under the WASM kernel
(see [docs/unkernel.md](../docs/unkernel.md)). The image is not itself a bootable
UEFI disk.

## Extreme build performance

Use `--extreme` to prioritize build speed over artifact size:

```bash
DAGGER_PROGRESS=plain dagger run python build-system/dagger_pipeline.py --plain --extreme
DAGGER_PROGRESS=plain dagger run python build-system/dagger_pipeline_arm64.py --plain --extreme
DAGGER_PROGRESS=plain dagger run python build-system/dagger_pipeline_wsl.py --plain --extreme
DAGGER_PROGRESS=plain dagger run python build-system/dagger_pipeline_ext4.py --plain --extreme
```

Extreme mode uses level 1 compression. Parallel xz and SquashFS compression use all available CPU cores by default; WSL gzip remains single-threaded. The x86_64 pipeline also exports up to four artifact chunks concurrently. Artifacts are larger, and CPU, memory, disk, and network usage increase. Default build behavior is unchanged.

Set `REGICIDE_BUILD_JOBS` to cap compression workers or `REGICIDE_EXPORT_JOBS` to cap x86_64 export workers. Both values must be positive integers, and export concurrency must be between 1 and 4. For example:

```bash
REGICIDE_BUILD_JOBS=8 REGICIDE_EXPORT_JOBS=2 \
  DAGGER_PROGRESS=plain dagger run python build-system/dagger_pipeline.py --plain --extreme
```

After a successful build, metrics are written under `build-system/arch/output/` as `regicide-build-metrics.json` for x86_64, `regicide-build-metrics-arm64.json` for ARM64, `regicide-build-metrics-arm64-ext4.json` for the ARM64 ext4 pipeline, and `regicide-build-metrics-wsl.json` for WSL. The JSON schema contains `profile` (`default` or `extreme`), integer `build_jobs` and `export_jobs` worker counts, `stages_seconds` mapping stage names to durations in seconds, numeric `total_seconds`, and `artifacts_bytes` mapping artifact names to sizes in bytes. Metrics contain no secrets or host paths.

### Current verification blocker

On 2026-11-22, no new performance measurements were produced. `docker info` could not connect to `unix:///var/run/docker.sock` (`dial unix /var/run/docker.sock: connect: no such file or directory`), and Dagger could not start its local engine. The same-source benchmark, artifact validation, disposable-VM checks, and bare-metal certification remain unclaimed. See [STATUS.md](../STATUS.md) for source-gate results and full runtime diagnostics.

## Dagger Pipeline

The pipeline is a Python script using the Dagger SDK. It:

1. Starts from the official `archlinux:base` image, installing `base-devel` only when NVIDIA DKMS drivers are enabled.
2. Initializes the pacman keyring and installs `archlinux-keyring` plus base/boot tooling.
3. Installs a base Arch system with `pacman`.
4. Installs the official COSMIC desktop group from the `extra` repository (`pacman -S cosmic`).
5. Runs `post-install.sh` inside the container to configure services, initramfs, users, and Flatpak.
6. Produces a compressed `regicide-arch.tar.xz` and a SquashFS `regicide-arch.img`.
7. Optionally exports the tarball to `build-system/arch/output/` and runs a host-side QCOW2 builder:
   - `--qcow2` uses `build-qemu-image-guestfish.sh` (no loop devices, systemd-boot).
   - `--encrypt` uses `build-qemu-image.sh` (loop devices, GRUB, LUKS2).
8. With `--iso`, builds a bootable live ISO (GRUB + dracut dmsquash-live) and exports it to `build-system/arch/output/regicide-arch.iso`.

To regenerate the ISO from an existing tarball and SquashFS without a full rebuild:

```bash
DAGGER_PROGRESS=plain dagger run python build-system/dagger_pipeline.py --plain \
  --iso \
  --from-tarball build-system/arch/output/regicide-arch.tar.xz \
  --from-squashfs build-system/arch/output/regicide-arch.img
```

### Caching

Two Dagger cache volumes speed up repeated runs:

- `regicide-arch-pacman` — cached package downloads (`/var/cache/pacman/pkg`)
- `regicide-arch-alpine` — cached Alpine packages for the SquashFS stage

### Binary-only builds

COSMIC itself is already a pure pacman install on Arch (the `cosmic` group
from `extra`), so unlike the Gentoo variant there is no source-compiled
desktop stack. The one source build in the pipeline is the AUR
btrfs-assistant (`post-install.d/58-btrfs-assistant.sh`). Set
`REGICIDE_BINARY_ONLY=1` to skip it and produce an image made entirely of
pacman and Flatpak binaries:

```bash
REGICIDE_BINARY_ONLY=1 DAGGER_PROGRESS=plain dagger run python build-system/dagger_pipeline.py --plain
```

Browser policy: ungoogled-chromium is the only bundled browser (installed at
build time as an essential Flatpak, with a `Chromium` desktop-search alias in
`/usr/share/applications/regicide-chromium.desktop`). Firefox is deliberately
not shipped; `tests/test_binary_and_browser_policy.py` locks this in.

## Troubleshooting

- **Cache volume preservation**: the cache volumes above live in the Dagger
  engine container's `/var/lib/dagger` volume. If the engine container is
  recreated without reusing that volume, the pacman cache is lost and the next
  build re-downloads every package.
- **Wedged engine after suspend/resume**: Podman can report the engine
  container as "Up" while it is actually not running. Remove and recreate the
  engine container with the same `/var/lib/dagger` volume; a plain
  `podman restart` can fail with stale netavark/nftables state.

## Image Builders

Three QCOW2 builders are provided. The pipeline chooses automatically based on whether encryption is requested.

### `build-qemu-image.sh` (encrypted / full GRUB)

Creates a bootable UEFI QCOW2 image with:

- GPT partition table
- 512 MiB EFI system partition
- 12 GiB ROOTS Btrfs partition (optionally LUKS2-encrypted)
- 4 GiB OVERLAY Btrfs partition for writable overlay layers
- Remaining space as HOME Btrfs partition

It then:

- Extracts the tarball into ROOTS
- Creates overlay subvolumes on OVERLAY
- Generates `/etc/fstab` with overlay mounts
- Configures `mkinitcpio` with `sd-encrypt` and Btrfs hooks
- Installs GRUB for UEFI with LUKS modules when encryption is enabled
- Produces a `run-qemu.sh` helper script

### `build-qemu-image-guestfish.sh` (unencrypted / systemd-boot)

Pure libguestfs builder that requires no host loop devices and no chroot. It uses systemd-boot instead of GRUB and is the default for unencrypted `--qcow2` pipeline builds. Encrypted images are not supported; use `build-qemu-image.sh` for LUKS2.

### `build-qemu-image-guestmount.sh` (unencrypted / GRUB via FUSE)

Alternative libguestfs builder using guestmount/FUSE and GRUB. Also requires no loop devices and accepts `.tar.xz` input, but is not invoked by the pipeline by default.

## Why Arch?

The previous Gentoo/Catalyst pipeline relied on loop-device setup for Catalyst snapshots, which fails inside nested Dagger containers. Arch Linux provides:

- A clean `pacman`-based install model with no loop-device requirement
- Official COSMIC desktop packages in the `extra` repository
- Familiar mkinitcpio/initramfs tooling for LUKS/Btrfs boot
- Smaller, faster base image updates for CI builds

## Differences from RegicideOS (Gentoo)

| Component | RegicideOS | RegicideOSArch |
|-----------|------------|----------------|
| Base distro | Gentoo | Arch Linux |
| Stage builder | Catalyst | `pacman` |
| Initramfs | `dracut` | `mkinitcpio` |
| Kernel path | `/boot/vmlinuz` | `/boot/vmlinuz-linux` |
| Initramfs path | `/boot/initramfs.img` | `/boot/initramfs-linux.img` |
| COSMIC source | GURU/cosmic-overlay | Official `extra` group `cosmic` |
| Output tarball | `stage4-amd64-systemd-cosmic.tar.xz` | `build-system/arch/output/regicide-arch.tar.xz` |
| Output SquashFS | `regicide-cosmic.img` | `regicide-arch.img` |
| Output QCOW2 | `regicide-cosmic.qcow2` | `build-system/arch/output/regicide-arch.qcow2` |

## Notes

- Encrypted QCOW2 builds must run on the host (not inside Dagger) because they need loop devices and root privileges. Unencrypted builds use the guestfish builder and avoid loop devices.
- No GitHub Actions configuration is included; the pipeline is designed to run locally or from any cron-capable scheduler.
- Root password is set to `regicide` in the image; change it immediately on first boot.
