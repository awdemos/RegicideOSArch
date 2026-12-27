<div align="center">

# RegicideOSArch

<!-- product-intro-video -->
<a href="https://github.com/awdemos/RegicideOSArch/releases/download/intro-video/awdemos-RegicideOSArch-intro.mp4?v=3"><img src="https://github.com/awdemos/RegicideOSArch/releases/download/intro-video/awdemos-RegicideOSArch-preview.gif?v=3" alt="RegicideOS Arch intro video preview (click for full video with sound)" width="100%"></a>

<p align="center"><a href="https://github.com/awdemos/RegicideOSArch/releases/download/intro-video/awdemos-RegicideOSArch-intro.mp4?v=3">Watch or download the intro video with sound (MP4)</a> | <a href="https://github.com/awdemos/RegicideOSArch/releases/download/intro-video/awdemos-RegicideOSArch-poster.jpg?v=3">Poster image</a></p>
<!-- /product-intro-video -->


An Arch Linux spin of RegicideOS: a Btrfs based operating system with the COSMIC desktop, container-first tooling, and AI-native experiments, built reproducibly with Dagger.

Converge and conquer, on Arch.

[![Arch Linux](https://img.shields.io/badge/Arch%20Linux-1793D1?style=for-the-badge&logo=arch-linux&logoColor=white)](https://archlinux.org/)
[![Rust](https://img.shields.io/badge/Rust-000000?style=for-the-badge&logo=rust&logoColor=white)](https://www.rust-lang.org/)
[![Linux](https://img.shields.io/badge/Linux-FCC624?style=for-the-badge&logo=linux&logoColor=black)](https://kernel.org/)
[![Btrfs](https://img.shields.io/badge/Btrfs-8db600?style=for-the-badge&logo=linux&logoColor=white)](https://btrfs.wiki.kernel.org/)
[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg?style=for-the-badge)](https://www.gnu.org/licenses/gpl-3.0)

</div>

## Contents

- [Status](#status)
- [Why this exists](#why-this-exists)
- [One family, one build system](#one-family-one-build-system)
- [Security is a practice](#security-is-a-practice)
- [Build](#build)
  - [Requirements](#requirements)
  - [Install Dagger](#install-dagger)
  - [Build the QCOW2 image](#build-the-qcow2-image)
  - [Prebuilt live ISO](#prebuilt-live-iso)
  - [Boot the image](#boot-the-image)
  - [Boot the live ISO with VNC](#boot-the-live-iso-with-vnc)
  - [Install to disk from the live ISO](#install-to-disk-from-the-live-iso)
  - [Build options](#build-options)
  - [Image builder environment variables](#image-builder-environment-variables)
  - [Extreme build performance](#extreme-build-performance)
  - [ARM64 build](#arm64-build)
  - [Ext4 image (unkernel)](#ext4-image-unkernel)
  - [WSL build](#wsl-build)
- [Operate](#operate)
- [Supply chain scripts](#supply-chain-scripts)
- [Experimental: Asterinas kernel](#experimental-asterinas-kernel)
- [Tests](#tests)
- [Agents](#agents)
- [Roadmap](#roadmap)
- [Contributing](#contributing)
- [License](#license)

## Status

Development. The Dagger pipeline builds an Arch-based rootfs, a SquashFS live image, and a bootable QCOW2 VM image. COSMIC reaches the greeter, the `regicide` user logs in, and Podman, Distrobox, and the NVIDIA open drivers are pre-installed. The ARM64 build is tested on NVIDIA Spark.

This is a side project. The Gentoo-based [RegicideOS](https://github.com/awdemos/RegicideOS) is primary. See [STATUS.md](STATUS.md) for source gates, runtime blockers, and what has actually been checked.

RELEASE: [RegicideOS v0.0.1](https://github.com/awdemos/RegicideOS/releases/tag/v0.0.1) includes a prebuilt `regicide-arch.iso` live ISO in split chunks with SHA256 checksums.

## Why this exists

RegicideOSArch is an Arch Linux variant of [RegicideOS](https://github.com/awdemos/RegicideOS). It keeps the immutable Btrfs root, the COSMIC desktop, container-first tooling, and the AI-native goals. It uses Arch and `pacman` in place of Gentoo and Portage.

Arch provides official COSMIC packages in `extra` and a clean binary install path. That makes nested-container builds smaller and faster. The current image ships 536 packages with no compiler toolchain. The Gentoo variant ships 905 with a full toolchain. WSL and ARM64 builds follow the same path.

This is a side project. Gentoo-based [RegicideOS](https://github.com/awdemos/RegicideOS) remains the primary distribution.

## One family, one build system

[RegicideOS](https://github.com/awdemos/RegicideOS) is the primary Gentoo base. RegicideOSArch is the faster Arch variant. Dagger is the shared, repeatable build discipline across both. It keeps build steps in code and artifacts checksummed. Releases go through the existing channels.

regicideDB is the Turso-backed per-agent database and audit substrate. Agent state and audit records live there, so a run can be reviewed after the fact.

Built in the open.

## Security is a practice

Security is a set of checks, not a badge.

The root filesystem is immutable Btrfs. Overlay snapshots cover `/etc`, `/var`, and `/usr`, and rollback is a command. Images are verified with SHA256 before install. Archive extraction is covered by hardened tests. Containers are rootless where possible, with Podman and Distrobox for app compatibility.

We do not claim final security review, end-to-end build certification, or bare-metal certification. See [STATUS.md](STATUS.md) for the source gates, runtime blockers, and what has actually been checked.

## Build

The Dagger pipeline produces a compressed rootfs tarball, a SquashFS live image, a bootable QCOW2 VM image, and with `--iso` a bootable live ISO at `build-system/arch/output/regicide-arch.iso`. A prebuilt live ISO is in the [v0.0.1 release](https://github.com/awdemos/RegicideOS/releases/tag/v0.0.1).

### Requirements

- 64-bit x86_64 or aarch64 host (aarch64 builds use a separate pipeline, see [ARM64 build](#arm64-build))
- 12GB disk space minimum (20GB recommended)
- UEFI firmware (or OVMF for VMs)
- Internet connection
- Docker or Podman for Dagger

The Dagger engine image needs to create the `dagger0` bridge, so it cannot run under rootless Podman. If `docker` points at a rootless Podman socket, start the rootful socket:

```bash
sudo systemctl enable --now podman.socket
DOCKER_HOST=unix:///run/podman/podman.sock sudo -E dagger run python build-system/dagger_pipeline.py --plain
```

### Install Dagger

```bash
curl -fsSL https://dl.dagger.io/dagger/install.sh | bash
```

### Build the QCOW2 image

```bash
cd /path/to/RegicideOSArch
DAGGER_PROGRESS=plain dagger run python build-system/dagger_pipeline.py --qcow2
```

Outputs:

- `build-system/arch/output/regicide-arch.tar.xz`: compressed rootfs. Built unconditionally and consumed by the host-side QCOW2 builders (`--qcow2` / `--encrypt`), which unpack it to format a disk image. It is not the artifact used for live boots.
- `build-system/arch/output/regicide-arch.img`: live SquashFS payload, built in-engine from the extracted tarball and exported chunked. This is what a live boot mounts.
- `build-system/arch/output/regicide-arch.qcow2`: bootable VM disk (only with `--qcow2` or `--encrypt`).

SAFETY: `regicide-arch.img` is not a bootable USB image. It is the live SquashFS payload. Use the ISO for USB and bare metal. Use `regicide-arch.tar.xz` only as input to the host QCOW2 builders, not for live boots.

### Prebuilt live ISO

Download the split ISO chunks from the [v0.0.1 release](https://github.com/awdemos/RegicideOS/releases/tag/v0.0.1), reassemble, and verify:

```bash
cat regicide-arch.iso.part* > regicide-arch.iso
sha256sum -c regicide-arch.iso.sha256
```

SAFETY: Always check the SHA256 digest before using a downloaded image.

The ISO boots under UEFI in QEMU or virt-manager, or from a USB drive. Identify the USB device (`/dev/sdX`), unmount its partitions, and write the ISO:

```bash
sudo umount /dev/sdX*
sudo dd if=regicide-arch.iso of=/dev/sdX bs=4M status=progress conv=fsync
```

To rebuild a matching ISO from an existing tarball and SquashFS:

```bash
DAGGER_PROGRESS=plain dagger run python build-system/dagger_pipeline.py --plain \
  --iso \
  --from-tarball build-system/arch/output/regicide-arch.tar.xz \
  --from-squashfs build-system/arch/output/regicide-arch.img
```

### Boot the image

```bash
sudo ./build-system/arch/output/run-qemu.sh
```

Or manually:

```bash
cp /usr/share/OVMF/OVMF_VARS.fd /tmp/ovmf-vars.fd
qemu-system-x86_64 \
    -enable-kvm -m 8G -smp 4 -cpu host -machine type=q35,accel=kvm \
    -drive if=pflash,format=raw,readonly=on,file=/usr/share/OVMF/OVMF_CODE.fd \
    -drive if=pflash,format=raw,file=/tmp/ovmf-vars.fd \
    -drive file=build-system/arch/output/regicide-arch.qcow2,format=qcow2,if=virtio \
    -netdev user,id=net0,hostfwd=tcp::2222-:22 \
    -device virtio-net-pci,netdev=net0 \
    -vga qxl -vnc localhost:1 \
    -serial file:/tmp/regicide-serial.log \
    -monitor unix:/tmp/regicide-monitor.sock,server,nowait \
    -daemonize
```

Connect via noVNC:

```bash
python -m websockify --web /usr/share/novnc 6081 localhost:5901
```

Then open `http://localhost:6081/vnc.html?host=localhost&port=6081&autoconnect=true`.

SAFETY: Default credentials are `regicide` / `regicide`. Root uses the same password. Change it on first boot.

### Boot the live ISO with VNC

The live ISO boots headlessly with a VNC viewer watching the COSMIC greeter:

```bash
cp /usr/share/OVMF/OVMF_VARS.fd /tmp/regicide-iso-vars.fd
chmod u+w /tmp/regicide-iso-vars.fd
qemu-img create -f qcow2 /tmp/regicide-iso-test.qcow2 30G
qemu-system-x86_64 -enable-kvm -m 8G -smp 4 -cpu host \
    -machine type=q35,accel=kvm \
    -drive if=pflash,format=raw,readonly=on,file=/usr/share/OVMF/OVMF_CODE.fd \
    -drive if=pflash,format=raw,file=/tmp/regicide-iso-vars.fd \
    -cdrom build-system/arch/output/regicide-arch.iso \
    -drive file=/tmp/regicide-iso-test.qcow2,format=qcow2,if=virtio \
    -netdev user,id=net0,hostfwd=tcp::2225-:22 \
    -device virtio-net-pci,netdev=net0 \
    -vga std -vnc :0
```

Connect any VNC client to `localhost:5900` and log in as `regicide` / `regicide` over forwarded SSH on port `2225`.

### Install to disk from the live ISO

The ISO is the finished image plus installation media only, so it installs itself. Boot the stick and walk away: `regicide-autoinstall.service` runs before the desktop, writes the full image to the target disk (auto-picked: largest non-removable disk that is not the live media), prints progress on tty1, and powers off when done. Log in as `regicide` / `regicide` (or `root`) after rebooting from the installed disk. Settings live in `/etc/regicide-install.conf` (overlay-writable in the live session): `AUTO_INSTALL=0` disables boot-time install, `TARGET_DISK` pins the disk. Failure never bricks the boot: the service logs to `/tmp/regicide-install.log`, tells you on tty1, and continues to the desktop.

Interactive fallback (still available if you closed the window or disabled auto-install): an XDG autostart entry (`/etc/xdg/autostart/regicide-installer.desktop`) launches `/usr/local/bin/regicide-installer`, which runs `sudo /usr/local/bin/regicide-install` in an xterm that stays open on crash. (cosmic-term cannot exec arbitrary commands in this image, its `-e` segfaults, so xterm under XWayland is used.) The launcher only fires on live media, it checks that the root filesystem is squashfs/overlay/ramfs, so it does not pop up on an installed system.

The interactive installer offers two paths:

1. **Install RegicideOSArch to disk (default, recommended)**: replays the full live image onto the target disk. GPT layout EFI (512M, vfat) + ROOTS (12G, btrfs `/`) + OVERLAY (4G, btrfs, overlayfs uppers for `/etc`, `/var`, `/usr`) + HOME (rest, btrfs, subvol `home` seeded from the image). Identical layout to the QEMU disk images built by `build-qemu-image.sh`, including GRUB (`--removable`, UEFI), regenerated initramfs, fstab, overlay mount units, fresh machine-id, and your chosen root/regicide passwords (empty = account locked). The rootfs comes from `live/rootfs.img` on the ISO, so no network is needed. Destructive: it requires you to type the target disk name to confirm, and refuses the live medium. Pressing Enter at the disk prompt auto-picks when exactly one candidate disk exists. UEFI only.
2. **archinstall**: the stock [Arch guided installer](https://github.com/archlinux/archinstall). Produces a plain Arch system, *not* RegicideOSArch (no services, Flatpaks, COSMIC idle config, or NVIDIA tuning). For comparison or recovery only.

If you closed the installer window, relaunch it manually:

```bash
sudo /usr/local/bin/regicide-install
```

Unattended/testing mode (also used by the CI install test):

```bash
sudo env REGICIDE_INSTALL_AUTO="disk=vda;rootpw=***;userpw=***;hostname=regicideos;confirm=YES" \
    /usr/local/bin/regicide-install
```

### Build options

| Flag | Purpose |
|------|---------|
| `--no-nvidia` | Skip the NVIDIA open-source driver stack (useful for CPU-only VMs or ISO prep). Also skips `base-devel` in the build container. |
| `--no-vm-extras` | Skip VM-only packages (`linux-firmware`, `qemu-guest-agent`, `spice-vdagent`) and their services. |
| `--no-defer-flatpaks` | Install all Flatpak apps during the image build instead of on first boot. |
| `--qcow2-size SIZE` | Set the output disk size, e.g. `30G` (default: `20G`). |
| `--qcow2-output PATH` | Set a custom output path for the QCOW2 image. |
| `--iso` | Also build a bootable live ISO (`build-system/arch/output/regicide-arch.iso`). |
| `--from-tarball PATH` | Reuse an existing tarball instead of rebuilding it in Dagger. |
| `--from-squashfs PATH` | Reuse an existing SquashFS image instead of rebuilding it in Dagger. |

Examples:

```bash
# Slim CPU-only VM image with no NVIDIA drivers and all Flatpaks pre-installed
DAGGER_PROGRESS=plain dagger run python build-system/dagger_pipeline.py --qcow2 --no-nvidia --no-defer-flatpaks

# Encrypted build (uses GRUB + LUKS2; prompts for a passphrase)
DAGGER_PROGRESS=plain dagger run python build-system/dagger_pipeline.py --encrypt
```

### Image builder environment variables

The QCOW2 builders read optional environment variables to size partitions. Defaults preserve the original layout.

| Variable | Default | Notes |
|----------|---------|-------|
| `REGICIDE_DISK_SIZE` | `20G` | Total raw disk size before QCOW2 conversion. |
| `REGICIDE_EFI_SIZE` | `512M` | EFI system partition. |
| `REGICIDE_ROOTS_SIZE` | `14G` (`12G` for encrypted builds) | Btrfs root partition. Increase if pre-installing many packages. |
| `REGICIDE_OVERLAY_SIZE` | `4G` | Overlay upperdir partition for writable `/etc`, `/var`, `/usr`. |

Example:

```bash
REGICIDE_ROOTS_SIZE=20G REGICIDE_OVERLAY_SIZE=8G \
  DAGGER_PROGRESS=plain dagger run python build-system/dagger_pipeline.py --qcow2
```

### Extreme build performance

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

### ARM64 build

The ARM64 variant builds an Arch-based **aarch64** rootfs, SquashFS image, and unencrypted systemd-boot QCOW2 VM disk using `build-system/dagger_pipeline_arm64.py`. Tested on NVIDIA Spark.

Host prerequisites:

- aarch64 Linux host with `/dev/kvm`
- Docker (or rootful Podman) for Dagger
- QEMU plus firmware, installed as system packages (recommended, nonstandard prefixes like linuxbrew are not on the sudo PATH):

  ```bash
  sudo apt install qemu-system-arm qemu-efi-aarch64 qemu-utils
  ```

- Host tools used by the QCOW2 builder (`build-system/arch/build-qemu-image-arm64.sh`): `sgdisk`, `mkfs.vfat`, `mkfs.btrfs`, `losetup`, `partprobe`, `partx`, `kpartx`, `python3`
- Dagger SDK installed into a Python venv (the default `python3` on some hosts is a pip-less environment, and `dagger run` uses `python` from PATH):

  ```bash
  python3 -m venv .dagger-venv
  .dagger-venv/bin/pip install 'dagger-io==<dagger version>'
  export PATH="$PWD/.dagger-venv/bin:$PATH"
  ```

  Note: the PyPI package is `dagger-io`. `pip install dagger` installs an unrelated project.

Build:

```bash
cd /path/to/RegicideOSArch
DAGGER_PROGRESS=plain dagger run python build-system/dagger_pipeline_arm64.py --qcow2
```

Useful options: `--qcow2` (build the disk), `--no-defer-flatpaks` (install Flatpaks during build instead of on first boot), `--qcow2-size 30G`, `--plain`.

Outputs:

- `build-system/arch/output/regicide-arch-arm64.tar.xz`: compressed rootfs
- `build-system/arch/output/regicide-arch-arm64.img`: live SquashFS payload (do NOT boot this directly with `-kernel`, it is not a bootable disk)
- `build-system/arch/output/regicide-arch-arm64.qcow2`: bootable UEFI VM disk

Boot:

```bash
sudo ./build-system/arch/output/run-qemu-aarch64.sh
```

The runner starts UEFI (AAVMF), virtio-blk, 4G / 4 CPUs, VNC on `:1`, SSH on `localhost:2222`, and a serial log under `output/logs/`. Log in as `regicide` / `regicide`. If the runner script does not exist yet (first build), re-run the pipeline with `--qcow2`, it produces both the disk and the runner.

> **sudo + PATH caveat**: the QCOW2 builder needs root (loop mount plus partitioning). If QEMU tools live in a nonstandard prefix (for example `/home/linuxbrew/.linuxbrew/bin`), `sudo` resets PATH and the build fails with `required command 'qemu-img' not found`. Either install via `apt` (recommended) or pass PATH through:
>
> ```bash
> sudo env "PATH=$PATH" build-system/arch/build-qemu-image-arm64.sh \
>   build-system/arch/output/regicide-arch-arm64.tar.xz \
>   build-system/arch/output/regicide-arch-arm64.qcow2 \
>   20G
> ```

### Ext4 image (unkernel)

A dedicated Dagger pipeline produces a `kwroot`-labelled ext4 image of the same ARM64 rootfs, intended for unkernel (`unkernel --distro`), whose wasm kernel supports only ext2/ext3/ext4/erofs:

```bash
DAGGER_PROGRESS=plain dagger run python build-system/dagger_pipeline_ext4.py --plain --extreme
```

Useful options: `--ext4-size 16G`, `--ext4-output <path>`, `--no-defer-flatpaks`, `--plain`.

Output: `build-system/arch/output/regicide-arch-arm64.ext4`, plus `regicide-build-metrics-arm64-ext4.json`. The pipeline refuses to overwrite the image while a process has it open. `bash build-system/tests/ext4-smoke-test.sh [--boot]` verifies format, label, metrics, and (with `--boot`) an actual unkernel boot. See [docs/unkernel.md](docs/unkernel.md) for the boot recipe and the host requirements.

### WSL build

A separate Dagger pipeline builds a WSL2-ready rootfs tarball.

```bash
DAGGER_PROGRESS=plain dagger run python build-system/dagger_pipeline_wsl.py --plain
```

Output: `build-system/arch/output/regicide-arch-wsl.tar.gz`, a gzip-compressed rootfs for `wsl --import`.

From Windows PowerShell or CMD:

```powershell
wsl --import RegicideOSArch C:\WSL\RegicideOSArch \
  \\wsl$\<distro>\home\<user>\code\personal\RegicideOSArch\build-system\arch\output\regicide-arch-wsl.tar.gz \
  --version 2
```

Then start it:

```powershell
wsl -d RegicideOSArch
```

SAFETY: Default credentials are `regicide` / `regicide`. `wsl.conf` sets `regicide` as the default user and enables systemd.

## Operate

RegicideOSArch ships with a small update and rollback toolkit, the `regicide-update` Python package under `src/regicide_update` (Python 3.12 or newer). It operates on the Btrfs `/overlay` subvolumes (`etc`, `var`, `usr`) and snapshots them under `/roots/.regicide-snapshots`. All commands require root privileges. The console scripts defined in `pyproject.toml` are `regicide-update`, `regicide-rollback`, `regicide-image`, and `regicide-boot-revert`.

### Package management

Use `regicide-update` instead of `pacman`. Every transaction is snapshotted and can be rolled back:

```bash
# Sync package databases
sudo regicide-update sync

# Upgrade all installed packages
sudo regicide-update upgrade

# Install or remove packages
sudo regicide-update install firefox
sudo regicide-update remove firefox
```

If a transaction fails, `regicide-update` schedules a revert to the pre-transaction snapshot. Reboot to roll back.

### Snapshot rollback

```bash
# List available snapshot sets
sudo regicide-rollback list

# Revert to a snapshot at the next boot
sudo regicide-rollback revert 2026-07-08_12:00:00_pre_upgrade

# Cancel a pending revert
sudo regicide-rollback revert --cancel
```

The `regicide-rollback-apply.service` unit in `data/` applies the chosen snapshot before `/etc`, `/var`, and `/usr` are mounted.

### Rootfs update

To replace the base rootfs with a newer release tarball:

```bash
# Download a release image
sudo regicide-image fetch https://example.com/regicide-arch.tar.xz \
  --checksum-url https://example.com/regicide-arch.tar.xz.sha256

# Install it into /roots using the SHA256 digest from the trusted release source
sudo regicide-image install /var/cache/regicide-image/regicide-arch.tar.xz \
  --checksum "$EXPECTED_SHA256"
```

SAFETY: Set `EXPECTED_SHA256` to the digest from the trusted release source. The development-only `--allow-unverified` option bypasses verification. Do not use it for release images.

This extracts the tarball into `/roots` and reseeds the overlay subvolumes. The next boot uses the new base system and preserves user data on the HOME partition.

## Supply chain scripts

Release artifacts are handled by the scripts under `supply-chain/`:

- `check_determinism.sh`: checks that a rebuild reproduces the same artifact.
- `cyclonedx.py`: emits a CycloneDX software bill of materials (SBOM) for the build.
- `provenance.py`: records provenance metadata for an artifact.
- `sign.py`: signs artifacts using the settings in `supply-chain/signing-config.json`.
- `verify_release.py`: verifies a downloaded release against its checksums and signatures.

The CycloneDX and verification paths have tests in `tests/supply-chain/`. The ARM64 pipeline also runs `build-system/arch/stage7b-supply-chain.sh` as part of its staged build.

## Experimental: Asterinas kernel

An experimental harness for building and booting the [Asterinas](https://github.com/asterinas/asterinas) kernel alongside this codebase is provided under `build-system/asterinas/`. It is a research target, not a replacement for the Linux kernel that RegicideOSArch uses.

```bash
# Build the Asterinas kernel
cd build-system/asterinas
./build.sh

# Boot it interactively in QEMU
./run.sh

# Run a build + short-boot smoke test
./test.sh

# Run the Asterinas in-kernel test suite (longer)
./test-kernel.sh
```

See `build-system/asterinas/README.md` for prerequisites, the compatibility patch, and how the harness is structured.

## Tests

Python tests live under `tests/` and are configured in `pyproject.toml` (`testpaths = ["tests"]`, `pythonpath = ["src"]`). They cover the update and rollback toolkits (`test_cli_update.py`, `test_cli_rollback.py`, `test_cli_image.py`, `test_boot_revert.py`, `test_boot_entry.py`, `test_snapshots.py`, `test_root_ab.py`, `test_ab_root_integration.py`), the image and rootfs post-install steps (`test_image.py`, `test_rootfs_post_install.py`, `test_openrc_variant.py`, `test_ai_workforce_post_install.py`, `test_binary_and_browser_policy.py`), shared helpers (`test_common.py`, `test_integration.py`), build performance (`test_performance.py`), and the supply chain scripts (`tests/supply-chain/`).

The dev extra in `pyproject.toml` pulls in `pytest`, `dagger-io`, `toml`, and `hypothesis`, so install the project with its dev extra to get the test dependencies.

Shell-level checks sit next to the build code:

- `build-system/tests/vm-smoke-test.sh`: boots a built VM image and checks it comes up.
- `build-system/tests/ext4-smoke-test.sh`: verifies the ARM64 ext4 image format, label, and metrics, and with `--boot` an actual unkernel boot.
- `build-system/arch/stage7-verify.sh` and `build-system/arch/stage8-vm-test.sh`: staged verification and VM test steps used by the pipelines.
- `build-system/arch/mutation-check-openrc.py`: checks the OpenRC variant of the init scripts.

## Agents

Deterministic steps an AI agent can follow. Paths assume the repo is cloned into the current working directory.

Build the QCOW2 image:

1. Run the Dagger pipeline.

   ```bash
   cd "$(pwd)"
   DAGGER_PROGRESS=plain dagger run python build-system/dagger_pipeline.py --qcow2
   ```

2. Verify the tarball exists.

   ```bash
   test -f "$(pwd)/build-system/arch/output/regicide-arch.tar.xz"
   ```

3. Verify the SquashFS image exists and is non-empty.

   ```bash
   test -s "$(pwd)/build-system/arch/output/regicide-arch.img"
   ```

4. Verify the QCOW2 image exists.

   ```bash
   test -s "$(pwd)/build-system/arch/output/regicide-arch.qcow2"
   ```

5. Success criterion: all commands return exit code `0` and the QCOW2 file has a partition table.

   ```bash
   sudo parted -s "$(pwd)/build-system/arch/output/regicide-arch.qcow2" print > /dev/null 2>&1
   ```

Boot the generated QCOW2:

1. Ensure no other QEMU process is holding the image.

   ```bash
   pkill -9 -f 'qemu-system-x86_64.*regicide-arch' 2>/dev/null || true
   ```

2. Start the VM with the generated runner script.

   ```bash
   sudo ./build-system/arch/output/run-qemu.sh
   ```

3. Success criterion: the VM reaches the COSMIC greeter. Log in as `regicide` / `regicide` and run:

   ```bash
   systemctl status systemd-logind
   ```

   It should report `active (running)`.

## Roadmap

- [x] Bootable Arch-based QCOW2 VM image
- [x] COSMIC Desktop integration
- [x] NVIDIA open-source driver installation
- [x] podman + distrobox container tooling
- [x] SSH and sudo enabled for default user
- [x] Bootable ISO with guided installer (autostart at login)
- [x] Dedicated disk installer replaying the full image (btrfs ROOTS/OVERLAY/HOME, GRUB, no network)
- [x] Unattended ISO install: boots, installs itself to the target disk, powers off (regicide-autoinstall.service)
- [ ] Rust replacements of core utilities
- [ ] AI-native system agents
- [ ] Merge learnings back into main RegicideOS (Gentoo)

## Contributing

This is a side project. Primary development stays on [RegicideOS](https://github.com/awdemos/RegicideOS). Contributions here are welcome for Arch-specific improvements, faster CI builds, and COSMIC packaging experiments.

Found a bug? File an issue in this repository with the command you ran, full logs, and your environment.

## License

RegicideOSArch is licensed under the **GNU General Public License v3.0**. See [LICENSE](LICENSE).

Built on the foundation of Arch Linux and the COSMIC Desktop ecosystem.

<div align="center">

**© 2026 Andrew White · RegicideOSArch (side project of RegicideOS)**

</div>


---

## Related book

**[Booting the Unreachable](https://leanpub.com/booting-the-unreachable)** by Andrew White: 23 chapters on unlocking encrypted remote Linux servers and recovering boot: LUKS, Clevis/Tang, TPM2, WireGuard in initramfs, kexec, and layered rollback.

Read the free sample and details on [Leanpub](https://leanpub.com/booting-the-unreachable). Launch coupon link ($15, 100 copies): https://leanpub.com/booting-the-unreachable/c/BOOT15

All 5 of Andrew White's technical books are also available together in the [Systems and AI Engineering Bundle](https://leanpub.com/b/andrew-white-systems-ai-library) ($45, free samples on each book page).
