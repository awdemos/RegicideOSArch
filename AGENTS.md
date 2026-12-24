# PROJECT KNOWLEDGE BASE — RegicideOSArch

AI-native Arch Linux image build: pacman-based COSMIC desktop, Dagger
pipelines, and a Python update/rollback suite (`regicide-update`).

## OVERVIEW
This is NOT a web/TypeScript project (an earlier revision of this file claimed
pnpm/TypeScript; that was wrong and has been removed). The repo is Python 3.12
(uv-managed) plus bash build scripts. No package.json, no node dev server.

## STRUCTURE
```
.
├── src/regicide_update/     # update/rollback/image CLIs (regicide-update etc.)
├── tests/                   # pytest suites (testpaths=tests, pythonpath=src)
├── build-system/
│   ├── dagger_pipeline.py       # amd64 COSMIC rootfs/QCOW2/ISO pipeline
│   ├── dagger_pipeline_arm64.py # arm64 variant
│   ├── dagger_pipeline_ext4.py  # ext4 image variant
│   ├── dagger_pipeline_wsl.py   # WSL rootfs variant
│   ├── dagger_common.py         # shared container/stage plumbing
│   ├── arch/                    # build scripts, post-install.d stages, output/
│   ├── arch/post-install.d/     # numbered post-install stages (00-90)
│   └── packages/                # pacman package lists per profile (vm.txt, ...)
├── scripts/                 # operational helpers
└── AGENTS.md                # this file
```

## SETUP COMMANDS
```bash
uv sync --extra dev                          # deps (pytest, dagger-io, hypothesis)
uv run python -m pytest                      # full test suite
uv run python -m pytest tests/test_image.py -q   # single file
```

## BUILD COMMANDS
```bash
# Rootfs + QCOW2 + ISO (needs a rootful Docker or Podman runtime)
DAGGER_PROGRESS=plain dagger run python build-system/dagger_pipeline.py --plain
# Regenerate ISO/QCOW2 from existing artifacts (no package rebuild)
DAGGER_PROGRESS=plain dagger run python build-system/dagger_pipeline.py --plain --iso \
  --from-tarball build-system/arch/output/regicide-arch.tar.xz \
  --from-squashfs build-system/arch/output/regicide-arch.img
```
Encrypted QCOW2 builds run on the host (loop devices + root), not in Dagger.

## CODE STYLE
- Python: 3.12+, uv-managed; keep tests hermetic (parse build sources; no
  Dagger engine, no QEMU, no root in unit tests).
- Bash: `set -euo pipefail` in every script; post-install stages are numbered
  and sourced in order by `dagger_common.post_install_stage_names()`.
- Build knobs are env vars (`REGICIDE_*`), forwarded explicitly through each
  dagger pipeline's post-install env dict — a knob missing from that dict is
  unreachable from the CLI.
- Image-affecting behavior gets a source-parsing regression test in `tests/`
  (see `tests/test_binary_and_browser_policy.py` for the pattern);
  mutation-check critical ones.

## DEPLOYMENT
No hosted deployment. Artifacts are local: `build-system/arch/output/`
(tarball, SquashFS, QCOW2, ISO). Push to `main` does not trigger CI (below).

## CI policy
Never use GitHub Actions in this project. Do not create or commit
`.github/workflows/` files, ever. If automation is needed, run it locally.

## INIT VARIANTS

OpenRC is a first-class init axis alongside systemd, selected by `REGICIDE_INIT`
(env) or `--init` (dagger_pipeline.py). `build-system/arch/init-common.sh` is
the single source of truth; source it from any script that branches on init.

**BLOCKER (verified 2026-12-21): the openrc variant is not buildable on Arch.**
Arch ships no openrc in core/extra, and no runit/s6/dinit/sysvinit either;
`base` hard-depends on systemd + systemd-sysvcompat. The only candidate is AUR
openrc 0.64.1, whose PKGBUILD passes `-Dpkg_prefix=''` and fails against meson
1.13 ("Unknown option: pkg_prefix") — reproduced in a clean archlinux:base
container. `build_arch_cosmic(init="openrc")` therefore raises
NotImplementedError instead of producing an image with no init. Unblocking
needs a fixed/vendored PKGBUILD or a different non-systemd init.

The plumbing below is correct and tested; it is the *package* that is missing.
Arch ships systemd through the `base` meta-package, so the OpenRC variant is an
explicit swap, not a rename:

| | systemd (default) | openrc |
|--|-------------------|--------|
| packages | `base` provides systemd | + `openrc` (`packages/init-openrc.txt`), then `pacman -Rns systemd` |
| mkinitcpio hook | `HOOKS=(base systemd ...)` | `HOOKS=(base openrc ...)` |
| service enabling | `systemctl enable` | `/etc/init.d` scripts + runlevel symlinks |
| time sync | `systemd-timesyncd` | `chronyd` |
| /etc /var /usr mounts | systemd `.mount` units | initramfs + OpenRC mount ordering |
| stage8 checks | `systemctl` / `journalctl` | `rc-service` / `rc-status` / `findmnt` |

- A wrong mkinitcpio hook panics the kernel with "Attempted to kill init"; the
  hook is interpolated, never hardcoded.
- `remove_packages` fails the build rather than shipping two init systems.
- `tests/test_openrc_variant.py` locks this plumbing; five mutations, all caught.