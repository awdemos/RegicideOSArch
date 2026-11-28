# unkernel / RegicideOSArch

Status as of 2026-11-28 (verified locally, not part of the Dagger certification).

## Verified (2026-11-28, second image)

- Rebuilt `regicide-arch-arm64.ext4` (post-install fixes below) boots under
  unkernel to the login prompt; login as `regicide`/`regicide` lands in
  `/home/regicide` (no `change directory failed: Permission denied`), the
  Gentoo bash color scheme is active (colored prompt/ls/grep), `README.txt`
  is present, and `fastfetch` runs with the RegicideOS crown logo. Verified
  end-to-end in the browser demo (xterm buffer inspection).
- Fixed root cause of the home-permission bug: `post-install.d/80-cleanup.sh`'s
  `chown --from=1000:1000 root:root /home -R` sweep was reverting the regicide
  user's own files to root; it now re-chowns `/home/regicide` to 1000:1000
  after the sweep. `72-gentoo-colors.sh` also aliases `neofetch`/`quickfetch`
  to `fastfetch`.
- Known guest-side failure under the wasm kernel only: `nftables.service`
  fails (the wasm kernel has no netfilter). Harmless for the demo; the unit
  matters on real VMs, so it stays enabled in the image.

## Verified (2026-11-28, first image)

- `build-system/arch/output/regicide-arch-arm64.ext4` exists: 20 GiB nominal,
  `kwroot` label, ext4 (extents, 64bit, huge files) — built by
  `build-system/dagger_pipeline_ext4.py` (see below).
- The image boots under unkernel: Linux 7.3.4+ starts, mounts the image read-only
  (`EXT4-fs (wda): mounted filesystem a5b4bff6… ro`), systemd comes up, and the
  guest reaches the Arch Linux ARM login prompt at hvc0. Verified by full boot
  log to `unkernel login:`. The `--input "echo …"` path races the systemd boot and
  does not reach the login prompt's shell — do not rely on `--input` for the
  guest shell; booting is the verified fact.

## What works

- unkernel (pithings/unkernel, npm package `unkernel@0.2.0-261127-3b71fa5`) runs on Node 26
  (JSPI required; the repo toolchain pins Node 22 which fails with a JSPI error). Use the
  Hermes-bundled Node 26:

      /home/andrewh/.hermes/tools/node-26.12.1-linux-arm64/bin/node

- Verified boot (base shell and Alpine distro):

      cd /tmp/unkernel-work   # npm install unkernel@0.2.0-261127-3b71fa5
      node node_modules/unkernel/dist/cli.mjs --distro alpine
      # Welcome to Alpine Linux v3.24 on unkernel (aarch64)

## What does NOT work, and why

Booting RegicideOSArch as the unkernel guest fails at kernel root= mount:

- `build-system/arch/output/regicide-arch-arm64.img` (SquashFS, 4.8 GiB): the wasm kernel
  supports ext2/ext3/ext4/fuseblk/erofs only — no squashfs. Boot attempt panics:
  `VFS: Unable to mount root fs on "/dev/wda"`.
- `build-system/arch/output/regicide-arch-arm64.qcow2` (live VM disk, 20 GiB virtual): its
  root partition (wda2, 14 GiB) is BTRFS (label `ROOTS`; wda3 `OVERLAY`, wda4 `HOME` are
  BTRFS too). The wasm kernel has no btrfs driver. `qemu-img` on the qcow2 is also refused
  by the live qemu process (PID 743086), so the disk cannot be converted while the VM
  runs.
- The extracted rootfs (`build-system/arch/output/regicide-arch-arm64.tar.xz`) has no
  ext4/erofs image — it is a file tree only (13 GiB, ~224k files, incl. a few
  `etc/ca-certificates/extracted/cadir` duplicate-entry warnings, inconsequential).

## The ext4 path (this pipeline)

The one route to a bootable RegicideOS image under unkernel — a kwroot-labelled
ext4 image of the rootfs — needs filesystem creation inside the image build.
Host-side filesystem creation is blocked by host policy, so the image is created
inside the Dagger container instead:

```sh
DAGGER_PROGRESS=plain dagger run python build-system/dagger_pipeline_ext4.py --plain --extreme
```

(`--extreme` is recommended; without it the tar stage is single-threaded xz and
can exceed a 10-minute window on this host.)

The pipeline (`build-system/dagger_pipeline_ext4.py`) reuses the same ARM64
rootfs build (same pacman cache), then creates
`build-system/arch/output/regicide-arch-arm64.ext4` (nominal size
`--ext4-size`, default `20G`, `kwroot` label) and
`regicide-build-metrics-arm64-ext4.json`. Options: `--ext4-size`, `--ext4-output`,
`--no-defer-flatpaks`, `--extreme`, `--plain`.

Then boot with:

```sh
node /tmp/unkernel-work/node_modules/unkernel/dist/cli.mjs \
  --distro build-system/arch/output/regicide-arch-arm64.ext4 \
  --timeout 120
```

What this gives you: a bootable *rootfs* (kernel + init + userland) under the
wASM kernel. It is not the UEFI/btrfs disk image — that remains the job of the
existing SquashFS/QCOW2 pipeline and qemu.

## Notes

- Do not boot `regicide-arch-arm64.qcow2`: a live qemu aarch64 VM (PID 743086, VNC :1)
  keeps it open. Use the disposable raw copy at /tmp/regicide-vm.raw while it runs.
- Base shell (`--distro none`) is fine for quick smoke tests; the Alpine distro is the
  known-good reference boot.
- `--mount` (host dir into guest) did not surface a readable mount inside 150 s on a
  13 GiB 9p tree; do not rely on that path for the full rootfs.

